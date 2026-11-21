from datetime import datetime
from decimal import Decimal
import re
import tkinter as tk
from tkinter import ttk, messagebox
from portfolio.portfolio import Portfolio
from rebalancer.calculator import CreateCalculator
from rebalancer.drift import calculate_allocation_drift

class AdjustmentsTab:
    def __init__(self, parent, portfolio: Portfolio, get_rebalance_duration, get_selected_target_percentage):
        """Initialize the adjustments tab."""
        self.parent = parent
        self.portfolio = portfolio
        self.get_rebalance_duration = get_rebalance_duration
        self.get_selected_target_percentage = get_selected_target_percentage
        self.create_tab()

    def create_tab(self):
        """Let both tables grow with the window and allow manual resizing."""
        self.layout_panes = ttk.Panedwindow(self.parent, orient=tk.VERTICAL)
        drift_frame = ttk.LabelFrame(self.layout_panes, text="Current Drift (reference, ex-cash)")
        self.drift_summary_var = tk.StringVar(master=self.parent)
        ttk.Label(drift_frame, textvariable=self.drift_summary_var, wraplength=740).pack(
            fill=tk.X, padx=5, pady=(2, 0)
        )

        drift_columns = (
            ("Asset", "Asset", 120),
            ("Current", "Current %", 90),
            ("Target", "Target %", 90),
            ("Drift", "Drift (pp)", 95),
            ("Relative", "Rel. drift %", 95),
            ("Status", "Status", 150),
        )
        drift_table = ttk.Frame(drift_frame)
        drift_table.pack(fill=tk.BOTH, expand=True, padx=5, pady=(0, 5))
        drift_table.rowconfigure(0, weight=1)
        drift_table.columnconfigure(0, weight=1)
        self.drift_tree = ttk.Treeview(
            drift_table, columns=tuple(col[0] for col in drift_columns),
            show="headings", height=5,
        )
        for column, heading, width in drift_columns:
            self.drift_tree.heading(column, text=heading)
            self.drift_tree.column(column, width=width, minwidth=width)
        self.drift_tree.tag_configure("review", foreground="#9C3600")
        self.drift_scrollbar = ttk.Scrollbar(drift_table, orient=tk.VERTICAL, command=self.drift_tree.yview)
        self.drift_tree.configure(yscrollcommand=lambda first, last: self._update_scrollbar(self.drift_scrollbar, first, last))
        self.drift_tree.grid(row=0, column=0, sticky="nsew")
        self.drift_scrollbar.grid(row=0, column=1, sticky="ns")

        btn_frame = ttk.Frame(self.parent)
        btn_frame.pack(side=tk.BOTTOM, fill=tk.X, padx=5, pady=5)
        ttk.Button(btn_frame, text="Export Report", command=self.export_report).pack(side=tk.RIGHT, padx=5)
        ttk.Button(btn_frame, text="Refresh", command=self.refresh_view).pack(side=tk.RIGHT, padx=5)

        plan_frame = ttk.LabelFrame(self.layout_panes, text="Execution Plan")
        self.plan_summary_var = tk.StringVar(master=self.parent)
        ttk.Label(plan_frame, textvariable=self.plan_summary_var, wraplength=740).pack(
            fill=tk.X, padx=5, pady=(2, 0)
        )
        plan_columns = (
            ("Asset", "Asset", 100),
            ("Current", "Current %", 90),
            ("End", "End %", 90),
            ("Adjustment", "Adjustment", 100),
            ("AdjPct", "Change (pp)", 90),
            ("Action", "Action", 210),
        )
        plan_table = ttk.Frame(plan_frame)
        plan_table.pack(fill=tk.BOTH, expand=True, padx=5, pady=(0, 5))
        plan_table.rowconfigure(0, weight=1)
        plan_table.columnconfigure(0, weight=1)
        self.adjustments_tree = ttk.Treeview(
            plan_table, columns=tuple(col[0] for col in plan_columns), show="headings",
        )
        for column, heading, width in plan_columns:
            self.adjustments_tree.heading(column, text=heading)
            self.adjustments_tree.column(column, width=width, minwidth=width)
        self.plan_scrollbar = ttk.Scrollbar(plan_table, orient=tk.VERTICAL, command=self.adjustments_tree.yview)
        self.adjustments_tree.configure(yscrollcommand=lambda first, last: self._update_scrollbar(self.plan_scrollbar, first, last))
        self.adjustments_tree.grid(row=0, column=0, sticky="nsew")
        self.plan_scrollbar.grid(row=0, column=1, sticky="ns")

        # Both panes receive extra height on resize; the plan keeps a little more.
        self.layout_panes.add(plan_frame, weight=3)
        self.layout_panes.add(drift_frame, weight=2)
        self.layout_panes.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

    @staticmethod
    def _update_scrollbar(scrollbar, first, last):
        scrollbar.set(first, last)
        if float(first) <= 0 and float(last) >= 1:
            scrollbar.grid_remove()
        else:
            scrollbar.grid()

    def refresh_view(self):
        """Refresh drift even when an execution plan cannot be calculated."""
        for tree in (self.drift_tree, self.adjustments_tree):
            for item in tree.get_children():
                tree.delete(item)
        self.plan_summary_var.set("")

        selected, current_allocation, invested_value, drifts = self._allocation_data()
        excluded_value = sum(current_allocation.values()) - invested_value
        self.drift_summary_var.set(
            f"Invested assets (ex-cash): {invested_value:,.2f}  |  "
            f"Excluded cash / cash positions: {excluded_value:,.2f}"
            + ("  |  No positive invested balance" if invested_value <= 0 else "")
        )
        for row in drifts:
            self.drift_tree.insert(
                "", tk.END, values=self._drift_values(row),
                tags=("review",) if row.status.startswith("Review") else (),
            )

        rebalance_duration = self.get_rebalance_duration()
        if not self._valid_duration(rebalance_duration):
            return
        try:
            adjustments, plan_current, cash_flow = self._plan_data(rebalance_duration, selected, current_allocation)
            for asset, (amount, end_pct) in adjustments.items():
                self.adjustments_tree.insert(
                    "", tk.END,
                    values=self._plan_values(asset, plan_current[asset], amount, end_pct, rebalance_duration),
                )
            self.plan_summary_var.set(self._plan_summary(rebalance_duration, cash_flow))
        except Exception as exc:
            for item in self.adjustments_tree.get_children():
                self.adjustments_tree.delete(item)

    def export_report(self):
        """Export the rebalancing report to a file."""
        try:
            rebalance_duration = self.get_rebalance_duration()
            if not self._valid_duration(rebalance_duration):
                messagebox.showerror("Export Error", "Invalid rebalance duration")
                return

            selected, current_allocation, invested_value, drifts = self._allocation_data()
            adjustments, plan_current, cash_flow = self._plan_data(rebalance_duration, selected, current_allocation)

            # Create a simple report
            report = "Portfolio Rebalancing Report\n"
            report += "============================\n"

            report += f"Total Assets: {self.portfolio.total_value:>12.2f}\n"
            report += "\nExecution Plan:\n"
            report += "---------------\n"
            report += self._plan_summary(rebalance_duration, cash_flow) + "\n"
            for order, assets in (("alphabetical order", sorted(adjustments)), ("adjustment order", adjustments)):
                report += f"\nExecution Allocation ({order}):\n"
                report += f"{'Asset':<15} {'Current Value':>15} {'Current %':>10} {'End %':>10} {'Change (pp)':>12}\n"
                for asset in assets:
                    amount, end_pct = adjustments[asset]
                    _, current_pct, end_pct_text, _, change_pp, _ = self._plan_values(
                        asset, plan_current[asset], amount, end_pct, rebalance_duration
                    )
                    current_value = f"{plan_current[asset]:,.2f}" if asset != 'bank' else "N/A"
                    report += (
                        f"{self._asset_label(asset)} {current_value:>15} "
                        f"{current_pct:>10} {end_pct_text:>10} {change_pp:>12}\n"
                    )

            report += "\nAdjustments Needed:\n"
            report += "------------------\n"
            for asset, (amount, _) in adjustments.items():
                report += f"  {asset}: {self._action(asset, amount)} {abs(amount):,.2f}\n"
                
            # Keep the original trade amounts and daily/weekly schedule.
            report += f"\nRebalancing Plan ({rebalance_duration['value']} {rebalance_duration['unit']}s):\n"
            report += "---------------------------------------------\n"
            for asset, (amount, end_pct) in adjustments.items():
                if amount == 0:
                    continue
                action = self._plan_values(asset, plan_current[asset], amount, end_pct, rebalance_duration)[-1]
                report += f"  {asset}: {action}\n"

            report += "\nCurrent Drift (reference, ex-cash):\n"
            report += "----------------------------------\n"
            report += f"Invested assets (ex-cash): {invested_value:,.2f}\n"
            report += f"Excluded cash / cash positions: {sum(current_allocation.values()) - invested_value:,.2f}\n"
            report += f"{'Asset':<15} {'Current Value':>15} {'Current %':>10} {'Target %':>10} {'Drift (pp)':>11} {'Rel. drift':>12}  Status\n"
            for row in drifts:
                asset, current_pct, target_pct, drift_pp, relative_pct, status = self._drift_values(row)
                report += (
                    f"{self._asset_label(asset)} {row.current_value:>15,.2f} "
                    f"{current_pct:>10} {target_pct:>10} {drift_pp:>11} {relative_pct:>12}  {status}\n"
                )

            # Ask user for file location
            from tkinter import filedialog
            file_path = filedialog.asksaveasfilename(
                defaultextension=".txt",
                filetypes=[("Text files", "*.txt"), ("All files", "*.*")],
                initialfile=datetime.now().strftime("%Y-%m-%d.txt"),
                title="Save Rebalancing Report"
            )
            
            if not file_path:  # User canceled the dialog
                return
                
            # Save to file
            with open(file_path, "w", encoding='utf-8') as f:
                f.write(report)

            messagebox.showinfo("Export Complete", f"Report exported to {file_path}")

        except Exception as e:
            messagebox.showerror("Export Error", f"Failed to export report: {str(e)}")

    def _allocation_data(self):
        selected = self.get_selected_target_percentage()
        current = self.portfolio.current_allocation(merge=True)
        targets = self.portfolio.target_percentages(selected=selected)
        invested_value, drifts = calculate_allocation_drift(current, targets)
        return selected, current, invested_value, drifts

    def _plan_data(self, duration, selected, merged_current):
        calculator = CreateCalculator(self.portfolio, 'standard', selected)
        adjustments = calculator.calculate_adjustments(duration)
        raw_current = self.portfolio.current_allocation(merge=False)
        # Execution can split a configured asset class
        # Use the raw holding value for those rows instead of displaying zero.
        plan_current = {
            asset: merged_current.get(asset, raw_current.get(asset, Decimal(0)))
            for asset in adjustments
        }
        # Reuse the same calculation, never infer cash flow from trade amounts.
        return adjustments, plan_current, getattr(calculator, 'estimated_net_cash_flow', None)

    @staticmethod
    def _plan_summary(duration, cash_flow):
        period = f"{duration['value']} {duration['unit']}" + ("s" if duration['value'] != 1 else "")
        cash_text = "N/A (not provided by calculator)"
        if isinstance(cash_flow, (int, Decimal)) and not isinstance(cash_flow, bool):
            if Decimal(cash_flow).is_finite():
                cash_text = f"{cash_flow:+,.2f}"
        return f"Over {period}  |  Estimated net cash flow (before trades): {cash_text}"

    @staticmethod
    def _format_pct(value, signed=False):
        if value is None:
            return "N/A"
        return f"{value:+.2f}%" if signed else f"{value:.2f}%"

    def _drift_values(self, row):
        return (
            row.asset,
            self._format_pct(row.current_pct),
            self._format_pct(row.target_pct),
            f"{row.drift_pp:+.2f}" if row.drift_pp is not None else "N/A",
            self._format_pct(row.relative_drift_pct, signed=True),
            row.status,
        )

    @staticmethod
    def _action(asset, amount):
        if amount == 0:
            return "No Change"
        if asset == 'cash':
            return "Save" if amount > 0 else "Spend"
        if asset == 'bank':
            return "Transfer in" if amount > 0 else "Transfer out"
        return "Buy" if amount > 0 else "Sell"

    def _plan_values(self, asset, current_value, amount, end_fraction, duration):
        current_pct = end_pct = change_pp = None
        if asset != 'bank':
            if self.portfolio.total_value > 0:
                current_pct = Decimal(current_value) / Decimal(self.portfolio.total_value) * 100
            end_pct = Decimal(end_fraction) * 100
            if current_pct is not None:
                change_pp = end_pct - current_pct
        granularity = 'day' if duration['unit'] == 'day' else 'week'
        per_period = Decimal(amount) / Decimal(duration['value'])
        if duration['unit'] == 'month':
            per_period /= Decimal(365) / 7 / 12
        return (
            asset,
            self._format_pct(current_pct),
            self._format_pct(end_pct),
            f"{amount:,.2f}",
            f"{change_pp:+.2f}" if change_pp is not None else "N/A",
            f"{self._action(asset, amount)} {abs(per_period):,.2f} per {granularity}",
        )

    @staticmethod
    def _asset_label(asset):
        cjk_count = len(re.findall(r'[\u4E00-\u9FFF\u3400-\u4DBF\u3040-\u30FF\uAC00-\uD7AF]', asset))
        return asset + ' ' * max(0, 15 - len(asset) - cjk_count)

    @staticmethod
    def _valid_duration(duration):
        if not isinstance(duration, dict) or duration.get('unit') not in ('day', 'month'):
            return False
        value = duration.get('value')
        return (
            isinstance(value, (int, Decimal)) and not isinstance(value, bool)
            and Decimal(value).is_finite() and value > 0
            and (duration['unit'] != 'day' or value == int(value))
        )
