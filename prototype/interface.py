"""Interface graphique locale du prototype de réplication."""
from __future__ import annotations

import queue
import threading
from pathlib import Path

from config import Mode, SimConfig
from core.metadata import DataType, KeyMetadata, MetadataManager
from core.operation import OpKind
from simulation.cluster import Cluster


def simulate(mode: Mode, nodes: int, sales: int, seed: int, partition: bool) -> dict:
    metadata = MetadataManager({"stock": KeyMetadata(DataType.COUNTER)},
                               default=KeyMetadata(DataType.OPAQUE))
    cluster = Cluster(SimConfig(n_nodes=nodes, clock_drift_ms=0.0),
                      mode, metadata, seed=seed)
    initial = nodes * sales + 5
    cluster.submit(0, 0, OpKind.COUNTER_DELTA, "stock", initial)
    if partition:
        cluster.partition([{0}, set(range(1, nodes))], 45, 80)
    for node in range(nodes):
        for i in range(sales):
            cluster.submit(50 + i * 2, node, OpKind.COUNTER_DELTA, "stock", -1)
    cluster.run()
    return {"mode": mode.value, "stocks": [n.read("stock") for n in cluster.nodes.values()],
            "expected": initial - nodes * sales, "converged": cluster.converged(),
            "conflicts": cluster.metrics.conflicts_true,
            "merged": cluster.metrics.merged}


def main() -> None:
    import tkinter as tk
    from tkinter import ttk, messagebox

    root = tk.Tk()
    root.title("Laboratoire de réplication multi-maître")
    root.geometry("920x610")
    root.minsize(760, 480)
    style = ttk.Style(root)
    style.theme_use("clam")
    navy, blue, paper = "#173654", "#21618b", "#f2f5f8"
    root.configure(background=paper)
    style.configure(".", font=("Segoe UI", 10), background=paper, foreground=navy)
    style.configure("Header.TFrame", background="white")
    style.configure("Header.TLabel", background="white", foreground=navy)
    style.configure("Title.TLabel", font=("Georgia", 21, "bold"), foreground=navy)
    style.configure("Section.TLabel", font=("Segoe UI", 12, "bold"), foreground=blue)
    style.configure("Muted.TLabel", foreground="#526779")
    style.configure("Action.TButton", background=blue, foreground="white",
                    font=("Segoe UI", 10, "bold"), padding=(16, 8))
    style.map("Action.TButton", background=[("active", navy), ("disabled", "#8094a3")])
    style.configure("Treeview", rowheight=30, background="white", fieldbackground="white")
    style.configure("Treeview.Heading", background=navy, foreground="white",
                    font=("Segoe UI", 10, "bold"), padding=7)
    style.map("Treeview", background=[("selected", blue)], foreground=[("selected", "white")])

    header = ttk.Frame(root, style="Header.TFrame", padding=(22, 12))
    header.pack(fill="x")
    images = []
    assets = Path(__file__).resolve().parent / "assets"

    def add_logo(filename, max_width=200):
        try:
            image = tk.PhotoImage(file=str(assets / filename))
            factor = max(1, (image.width() + max_width - 1) // max_width,
                         (image.height() + 69) // 70)
            image = image.subsample(factor, factor)
            images.append(image)
            ttk.Label(header, image=image, style="Header.TLabel").pack(side="left", padx=6)
            return True
        except (tk.TclError, OSError):
            return False

    add_logo("logo-ucad.png")
    ttk.Label(header, text="│", style="Header.TLabel").pack(side="left", padx=10)
    if not add_logo("logo-edmi.png", max_width=280):
        ttk.Label(header, text="ED-MI", style="Header.TLabel",
                  font=("Georgia", 18, "bold")).pack(side="left", padx=6)
    ttk.Frame(root, height=3, style="Accent.TFrame").pack(fill="x")
    style.configure("Accent.TFrame", background=blue)
    panel = ttk.Frame(root, padding=22)
    panel.pack(fill="both", expand=True)
    ttk.Label(panel, text="Réplication multi-maître", style="Title.TLabel").pack(anchor="w")
    ttk.Label(panel, text="Simulation de stock et comparaison des stratégies de résolution",
              style="Muted.TLabel").pack(anchor="w", pady=(3, 16))
    ttk.Label(panel, text="Paramètres de simulation", style="Section.TLabel").pack(anchor="w", pady=(0, 6))
    controls = ttk.Frame(panel)
    controls.pack(fill="x")
    fields = {}
    for column, (label, default, low, high) in enumerate([
        ("Nœuds", "3", 2, 8), ("Ventes / nœud", "5", 1, 100),
        ("Graine", "42", 0, 999999),
    ]):
        ttk.Label(controls, text=label).grid(row=0, column=column, sticky="w", padx=5)
        value = tk.StringVar(value=default)
        ttk.Spinbox(controls, from_=low, to=high, textvariable=value, width=12).grid(
            row=1, column=column, sticky="w", padx=5)
        fields[label] = value
    ttk.Label(controls, text="Mode").grid(row=0, column=3, sticky="w", padx=5)
    mode = tk.StringVar(value="Tous")
    ttk.Combobox(controls, textvariable=mode, state="readonly", width=12,
                 values=["Tous"] + [m.value for m in Mode]).grid(row=1, column=3, padx=5)
    partition = tk.BooleanVar(value=False)
    ttk.Checkbutton(panel, text="Simuler une partition temporaire", variable=partition).pack(anchor="w", pady=8)
    status = tk.StringVar(value="Prêt")
    results = queue.Queue()
    columns = ("mode", "stock", "expected", "converged", "conflicts")
    table = ttk.Treeview(panel, columns=columns, show="headings", height=6)
    for col, title, width in zip(columns, ["Mode", "Stocks par nœud", "Attendu", "Convergence", "Conflits reçus"],
                                 [90, 200, 80, 105, 110]):
        table.heading(col, text=title)
        table.column(col, width=width, anchor="center")

    def poll():
        try:
            result = results.get_nowait()
        except queue.Empty:
            root.after(100, poll)
            return
        launch.configure(state="normal")
        if isinstance(result, Exception):
            status.set("Erreur")
            messagebox.showerror("Simulation", str(result))
            return
        table.delete(*table.get_children())
        for row in result:
            table.insert("", "end", values=(row["mode"], ", ".join(map(str, row["stocks"])),
                         row["expected"], "Oui" if row["converged"] else "Non", row["conflicts"]))
        status.set("Simulation terminée")

    def start():
        try:
            n, sales, seed = (int(fields[k].get()) for k in ("Nœuds", "Ventes / nœud", "Graine"))
            if not (2 <= n <= 8 and 1 <= sales <= 100 and 0 <= seed <= 999999):
                raise ValueError("Valeurs hors limites.")
        except ValueError as exc:
            messagebox.showerror("Paramètres", str(exc))
            return
        modes = list(Mode) if mode.get() == "Tous" else [Mode(mode.get())]
        split = partition.get()
        launch.configure(state="disabled")
        status.set("Simulation en cours…")

        def work():
            try:
                results.put([simulate(m, n, sales, seed, split) for m in modes])
            except Exception as exc:
                results.put(exc)

        threading.Thread(target=work, daemon=True).start()
        root.after(100, poll)

    launch = ttk.Button(panel, text="Lancer la simulation", command=start, style="Action.TButton")
    launch.pack(anchor="w", pady=(0, 16))
    ttk.Label(panel, text="Résultats de la simulation", style="Section.TLabel").pack(anchor="w", pady=(0, 6))
    table.pack(fill="both", expand=True)
    ttk.Label(panel, textvariable=status, style="Muted.TLabel").pack(anchor="w", pady=(8, 0))
    root.mainloop()


if __name__ == "__main__":
    main()
