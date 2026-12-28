"""Interface graphique locale du prototype de réplication."""
from __future__ import annotations

import queue
import threading
import time
from pathlib import Path

from config import Mode, SimConfig
from core.metadata import DataType, KeyMetadata, MetadataManager
from core.operation import OpKind
from simulation.cluster import Cluster

MODE_LABELS = {
    Mode.LWW.value: "LWW",
    Mode.VECTOR.value: "Horloges vectorielles",
    Mode.CRDT.value: "CRDT",
    Mode.HYBRID.value: "Hybride",
}
ALL_MODES = "Tous les modes"
STOCK_MARGIN = 5
LIMITS = {"nodes": (2, 8), "sales": (1, 100), "seed": (0, 999999)}
DEFAULTS = {"nodes": 3, "sales": 5, "seed": 42}

EXACT, GAP, DIVERGED = "exact", "ecart", "divergence"


def simulate(mode: Mode, nodes: int, sales: int, seed: int, partition: bool) -> dict:
    metadata = MetadataManager({"stock": KeyMetadata(DataType.COUNTER)},
                               default=KeyMetadata(DataType.OPAQUE))
    cluster = Cluster(SimConfig(n_nodes=nodes, clock_drift_ms=0.0),
                      mode, metadata, seed=seed)
    initial = nodes * sales + STOCK_MARGIN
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


def scenario_summary(nodes: int, sales: int) -> dict:
    """Quantités du scénario de vente pour les paramètres donnés."""
    return {"initial": nodes * sales + STOCK_MARGIN, "sold": nodes * sales,
            "expected": STOCK_MARGIN}


def verdict(result: dict) -> tuple[str, str]:
    """Classe un résultat de simulation et donne son libellé affiché."""
    stocks, expected = result["stocks"], result["expected"]
    if not result["converged"] or len(set(stocks)) > 1:
        return DIVERGED, "Répliques divergentes"
    if stocks[0] == expected:
        return EXACT, "Stock exact"
    try:
        return GAP, f"Écart de {stocks[0] - expected:+d}"
    except (TypeError, ValueError):
        return GAP, "Valeur inattendue"


def headline(results: list[dict]) -> tuple[str, str]:
    """Résume une série de résultats en une phrase."""
    exact = [r for r in results if verdict(r)[0] == EXACT]
    expected = results[0]["expected"]
    if len(results) == 1:
        code, label = verdict(results[0])
        name = MODE_LABELS.get(results[0]["mode"], results[0]["mode"])
        if code == EXACT:
            return code, f"{name} retrouve le stock attendu ({expected}) sur toutes les répliques."
        return code, f"{name} : {label.lower()} par rapport au stock attendu ({expected})."
    if len(exact) == len(results):
        return EXACT, f"Les {len(results)} modes retrouvent le stock attendu ({expected})."
    if not exact:
        return GAP, f"Aucun mode ne retrouve le stock attendu ({expected})."
    names = ", ".join(MODE_LABELS.get(r["mode"], r["mode"]) for r in exact)
    return GAP, (f"{len(exact)} mode{'s' if len(exact) > 1 else ''} sur {len(results)} "
                 f"retrouve{'nt' if len(exact) > 1 else ''} le stock attendu ({expected}) : {names}.")


def stocks_text(stocks: list) -> str:
    """Stock de chaque réplique, regroupé lorsque toutes concordent."""
    if len(stocks) > 3 and len(set(stocks)) == 1:
        return f"{stocks[0]} sur les {len(stocks)} nœuds"
    return "  ".join(map(str, stocks))


def _number(value) -> float:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0


def main() -> None:
    import tkinter as tk
    from tkinter import font as tkfont
    from tkinter import messagebox, ttk

    try:  # texte net sur les écrans Windows à forte densité
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

    root = tk.Tk()
    root.title("Laboratoire de réplication multi-maître")
    root.geometry("1120x720")
    root.minsize(980, 660)

    ink, muted, accent = "#14304a", "#5a6b7b", "#1f6aa5"
    paper, card, line = "#eef2f6", "#ffffff", "#d5dde5"
    tones = {EXACT: ("#1d7a4d", "#e6f4ec"), GAP: ("#a35a00", "#fdf1dd"),
             DIVERGED: ("#b3261e", "#fbe9e7")}

    families = set(tkfont.families(root))
    family = next((f for f in ("Segoe UI", "Helvetica Neue", "DejaVu Sans", "Arial")
                   if f in families), tkfont.nametofont("TkDefaultFont").actual("family"))
    f_base, f_small = (family, 10), (family, 9)
    f_bold, f_section = (family, 10, "bold"), (family, 12, "bold")
    f_title, f_figure = (family, 17, "bold"), (family, 15, "bold")

    root.configure(background=paper)
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", font=f_base, background=paper, foreground=ink)
    for name, background in (("Card", card), ("Header", card), ("Page", paper)):
        style.configure(f"{name}.TFrame", background=background)
        style.configure(f"{name}.TLabel", background=background, foreground=ink)
        style.configure(f"{name}Muted.TLabel", background=background, foreground=muted,
                        font=f_small)
    style.configure("Accent.TFrame", background=accent)
    style.configure("Title.TLabel", background=card, foreground=ink, font=f_title)
    style.configure("Section.TLabel", background=card, foreground=accent, font=f_section)
    style.configure("Field.TLabel", background=card, foreground=ink, font=f_bold)
    style.configure("Figure.TLabel", background=card, foreground=ink, font=f_figure)
    style.configure("Card.TCheckbutton", background=card, foreground=ink)
    style.map("Card.TCheckbutton", background=[("active", card)])
    style.configure("Action.TButton", background=accent, foreground="white",
                    font=f_bold, padding=(16, 9), borderwidth=0)
    style.map("Action.TButton", background=[("disabled", "#93a7b8"), ("active", ink)])
    style.configure("Ghost.TButton", background=card, foreground=accent, padding=(12, 7))
    style.map("Ghost.TButton", background=[("active", paper)])
    style.configure("TSpinbox", padding=5, arrowsize=14)
    style.configure("TCombobox", padding=5)
    style.configure("Treeview", rowheight=30, background=card, fieldbackground=card,
                    foreground=ink, borderwidth=0)
    style.configure("Treeview.Heading", background=ink, foreground="white",
                    font=f_bold, padding=7, relief="flat")
    style.map("Treeview.Heading", background=[("active", ink)])
    style.map("Treeview", background=[("selected", accent)], foreground=[("selected", "white")])
    style.configure("Run.Horizontal.TProgressbar", background=accent, troughcolor=line,
                    borderwidth=0, thickness=4)

    # ---------------------------------------------------------------- en-tête
    header = ttk.Frame(root, style="Header.TFrame", padding=(24, 12))
    header.pack(fill="x")
    images = []
    assets = Path(__file__).resolve().parent / "assets"

    def add_logo(filename, max_width, max_height=58):
        try:
            image = tk.PhotoImage(file=str(assets / filename))
        except (tk.TclError, OSError):
            return False
        factor = max(1, -(-image.width() // max_width), -(-image.height() // max_height))
        image = image.subsample(factor, factor)
        images.append(image)
        ttk.Label(header, image=image, style="Header.TLabel").pack(side="left", padx=(0, 14))
        return True

    add_logo("logo-ucad.png", 190)
    if not add_logo("logo-edmi.png", 280):
        ttk.Label(header, text="ED-MI", style="Title.TLabel").pack(side="left", padx=(0, 14))
    titles = ttk.Frame(header, style="Header.TFrame")
    titles.pack(side="right")
    ttk.Label(titles, text="Réplication multi-maître", style="Title.TLabel").pack(anchor="e")
    ttk.Label(titles, text="Comparaison des stratégies de résolution de conflits",
              style="HeaderMuted.TLabel").pack(anchor="e")
    ttk.Frame(root, height=3, style="Accent.TFrame").pack(fill="x")

    # ------------------------------------------------------------ barre d'état
    footer = ttk.Frame(root, style="Page.TFrame", padding=(24, 0, 24, 10))
    footer.pack(side="bottom", fill="x")
    status = tk.StringVar(value="Prêt. Réglez les paramètres puis lancez la simulation.")
    ttk.Label(footer, textvariable=status, style="PageMuted.TLabel").pack(side="left")
    progress = ttk.Progressbar(footer, mode="determinate", length=180,
                               style="Run.Horizontal.TProgressbar")

    body = ttk.Frame(root, style="Page.TFrame", padding=(24, 18, 24, 12))
    body.pack(fill="both", expand=True)
    body.columnconfigure(1, weight=1)
    body.rowconfigure(0, weight=1)

    def make_card(parent, **grid):
        outer = tk.Frame(parent, background=line)
        outer.grid(**grid)
        inner = ttk.Frame(outer, style="Card.TFrame", padding=18)
        inner.pack(fill="both", expand=True, padx=1, pady=1)
        return inner

    # ------------------------------------------------------------- paramètres
    side = make_card(body, row=0, column=0, sticky="ns", padx=(0, 18))
    buttons = ttk.Frame(side, style="Card.TFrame")
    buttons.pack(side="bottom", fill="x", pady=(12, 0))
    ttk.Label(side, text="Paramètres", style="Section.TLabel").pack(anchor="w")
    ttk.Label(side, text="Tous les nœuds vendent le même article.",
              style="CardMuted.TLabel").pack(anchor="w", pady=(2, 12))

    digits = (root.register(lambda text: text == "" or text.isdigit()), "%P")
    fields = {}
    for key, label, hint in (("nodes", "Nombre de nœuds", "2 à 8"),
                             ("sales", "Ventes par nœud", "1 à 100"),
                             ("seed", "Graine aléatoire", "reproductible")):
        caption = ttk.Frame(side, style="Card.TFrame")
        caption.pack(fill="x")
        ttk.Label(caption, text=label, style="Field.TLabel").pack(side="left")
        ttk.Label(caption, text=hint, style="CardMuted.TLabel").pack(side="right")
        value = tk.StringVar(value=str(DEFAULTS[key]))
        low, high = LIMITS[key]
        ttk.Spinbox(side, from_=low, to=high, textvariable=value, width=24,
                    validate="key", validatecommand=digits).pack(fill="x", pady=(3, 10))
        fields[key] = value

    ttk.Label(side, text="Mode de résolution", style="Field.TLabel").pack(anchor="w")
    mode = tk.StringVar(value=ALL_MODES)
    ttk.Combobox(side, textvariable=mode, state="readonly",
                 values=[ALL_MODES] + list(MODE_LABELS.values())).pack(fill="x", pady=(3, 10))
    partition = tk.BooleanVar(value=False)
    ttk.Checkbutton(side, text="Partition : isoler le nœud 0",
                    variable=partition, style="Card.TCheckbutton").pack(anchor="w")

    tk.Frame(side, height=1, background=line).pack(fill="x", pady=12)
    summary = tk.StringVar()
    ttk.Label(side, textvariable=summary, style="Card.TLabel", justify="left").pack(anchor="w")

    def read_fields():
        values = {}
        for key, value in fields.items():
            low, high = LIMITS[key]
            number = int(value.get())
            if not low <= number <= high:
                raise ValueError(key)
            values[key] = number
        return values

    def refresh_summary(*_):
        try:
            values = read_fields()
        except ValueError:
            summary.set("Valeurs hors limites.\n\n")
            return
        s = scenario_summary(values["nodes"], values["sales"])
        summary.set(f"Stock initial : {s['initial']}\nVentes au total : {s['sold']}\n"
                    f"Stock attendu : {s['expected']}")

    for value in fields.values():
        value.trace_add("write", refresh_summary)
    refresh_summary()

    # --------------------------------------------------------------- résultats
    main_card = make_card(body, row=0, column=1, sticky="nsew")
    ttk.Label(main_card, text="Résultats", style="Section.TLabel").pack(anchor="w")
    banner = tk.Label(main_card, anchor="w", justify="left", font=f_bold, padx=12, pady=9,
                      background=paper, foreground=muted,
                      text="Aucune simulation pour l'instant.")
    banner.pack(fill="x", pady=(8, 10))

    ttk.Label(main_card, text="Stock final de chaque réplique, par mode",
              style="Field.TLabel").pack(anchor="w")
    chart = tk.Canvas(main_card, height=230, background=card, highlightthickness=0)

    columns = ("mode", "stocks", "verdict", "conflicts", "merged")
    table = ttk.Treeview(main_card, columns=columns, show="headings", height=4,
                         selectmode="browse")
    for col, title, width, anchor in zip(
            columns, ("Mode", "Stock par nœud", "Verdict", "Conflits", "Fusions"),
            (170, 180, 150, 90, 80), ("w", "center", "w", "center", "center")):
        table.heading(col, text=title, anchor=anchor)
        table.column(col, width=width, minwidth=70, anchor=anchor)
    for code, (foreground, background) in tones.items():
        table.tag_configure(code, foreground=foreground, background=background)
    table.pack(side="bottom", fill="x")
    chart.pack(fill="both", expand=True, pady=(4, 10))

    state = {"rows": [], "started": 0.0, "total": 0}

    def draw_chart(*_):
        chart.delete("all")
        width, height = chart.winfo_width(), chart.winfo_height()
        rows = state["rows"]
        if width < 80 or height < 80:
            return
        if not rows:
            chart.create_text(width / 2, height / 2, fill=muted, font=f_base,
                              text="Le graphique apparaîtra ici après la simulation.")
            return
        left, right, top, bottom = 46, 104, 22, 34
        expected = _number(rows[0]["expected"])
        values = [_number(v) for r in rows for v in r["stocks"]] + [expected]
        low, high = min(0.0, min(values)), max(1.0, max(values))
        span = (high - low) * 1.12

        def y_of(value):
            return top + (height - top - bottom) * (1 - (value - low) / span)

        zero = y_of(0)
        for tick in sorted({low, 0.0, high}):
            y = y_of(tick)
            chart.create_line(left, y, width - right, y, fill=line)
            chart.create_text(left - 8, y, text=f"{tick:g}", anchor="e", fill=muted, font=f_small)
        chart.create_line(left, zero, width - right, zero, fill=muted)

        group = (width - left - right) / len(rows)
        for index, row in enumerate(rows):
            code = verdict(row)[0]
            colour = tones[code][0] if code != EXACT else accent
            x0 = left + index * group
            stocks = row["stocks"]
            bar = min(46.0, (group * 0.72) / len(stocks))
            start = x0 + (group - bar * len(stocks)) / 2
            for position, stock in enumerate(stocks):
                x = start + position * bar
                y = y_of(_number(stock))
                chart.create_rectangle(x + 2, min(y, zero), x + bar - 2, max(y, zero),
                                       fill=colour, outline="")
                if bar >= 22:
                    above = _number(stock) >= 0
                    chart.create_text(x + bar / 2, y - 8 if above else y + 8, text=str(stock),
                                      fill=ink, font=f_small)
            chart.create_text(x0 + group / 2, height - bottom + 16, fill=ink, font=f_bold,
                              text=MODE_LABELS.get(row["mode"], row["mode"]))
        y = y_of(expected)
        chart.create_line(left, y, width - right, y, fill=ink, dash=(5, 4))
        chart.create_text(width - right + 8, y, anchor="w", fill=ink, font=f_small,
                          text=f"attendu : {expected:g}")

    chart.bind("<Configure>", draw_chart)

    def show(rows):
        state["rows"] = rows
        table.delete(*table.get_children())
        for row in rows:
            code, label = verdict(row)
            table.insert("", "end", tags=(code,), values=(
                MODE_LABELS.get(row["mode"], row["mode"]),
                stocks_text(row["stocks"]), label, row["conflicts"], row["merged"]))
        if rows:
            code, text = headline(rows)
            banner.configure(text=text, foreground=tones[code][0], background=tones[code][1])
        else:
            banner.configure(text="Aucune simulation pour l'instant.",
                             foreground=muted, background=paper)
        draw_chart()

    results = queue.Queue()

    def finish():
        launch.configure(state="normal")
        progress.pack_forget()

    def poll():
        try:
            while True:
                item = results.get_nowait()
                if isinstance(item, Exception):
                    finish()
                    status.set("La simulation a échoué.")
                    messagebox.showerror("Simulation", str(item) or type(item).__name__)
                    return
                if isinstance(item, list):
                    finish()
                    show(item)
                    elapsed = time.perf_counter() - state["started"]
                    status.set(f"Simulation terminée en {elapsed:.1f} s "
                               f"({len(item)} mode{'s' if len(item) > 1 else ''}).")
                    return
                progress.configure(value=item)
                status.set(f"Simulation en cours… {item} / {state['total']}")
        except queue.Empty:
            root.after(80, poll)

    def start(*_):
        if str(launch.cget("state")) == "disabled":
            return
        try:
            values = read_fields()
        except ValueError:
            messagebox.showerror(
                "Paramètres", "Vérifiez les valeurs : nœuds de 2 à 8, ventes par nœud de 1 à 100, "
                              "graine de 0 à 999999.")
            return
        chosen = mode.get()
        modes = list(Mode) if chosen == ALL_MODES else [
            m for m in Mode if MODE_LABELS[m.value] == chosen]
        split = partition.get()
        state.update(started=time.perf_counter(), total=len(modes))
        launch.configure(state="disabled")
        progress.configure(maximum=len(modes), value=0)
        progress.pack(side="right")
        status.set(f"Simulation en cours… 0 / {len(modes)}")

        def work():
            try:
                rows = []
                for done, m in enumerate(modes, start=1):
                    rows.append(simulate(m, values["nodes"], values["sales"],
                                         values["seed"], split))
                    results.put(done)
                results.put(rows)
            except Exception as exc:
                results.put(exc)

        threading.Thread(target=work, daemon=True).start()
        root.after(80, poll)

    def reset():
        for key, value in fields.items():
            value.set(str(DEFAULTS[key]))
        mode.set(ALL_MODES)
        partition.set(False)
        show([])
        status.set("Paramètres réinitialisés.")

    launch = ttk.Button(buttons, text="Lancer la simulation  (Entrée)", command=start,
                        style="Action.TButton")
    launch.pack(fill="x")
    ttk.Button(buttons, text="Réinitialiser", command=reset, style="Ghost.TButton").pack(
        fill="x", pady=(6, 0))
    root.bind("<Return>", start)
    root.bind("<KP_Enter>", start)

    root.mainloop()


if __name__ == "__main__":
    main()
