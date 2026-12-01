import os
import sys
import socket
import threading
import webbrowser
import tkinter as tk
from tkinter import messagebox
import uvicorn

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from backend.database import init_db
from backend.ulife_sync import (
    get_dashboard_state,
    run_ulife_sync,
    update_activity_delivery_status,
)
from backend.ml_analytics import export_orange_csv
from backend.server import app as fastapi_app, get_lan_ip


def is_port_in_use(port: int = 8055) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


def start_embedded_cloud_server(port: int = 8055) -> None:
    if is_port_in_use(port):
        return

    def _run():
        uvicorn.run(fastapi_app, host="0.0.0.0", port=port, log_level="warning")

    threading.Thread(target=_run, daemon=True).start()


class PrazosUlifeCleanWindowsApp:
    """
    Versão minimalista e moderna para Windows (sem dashboard),
    focada exclusivamente na lista de pendências dos próximos 7 dias e avisos de 24h/2h.
    """

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Prazos Ulife")
        self.root.geometry("460x640")
        self.root.minsize(390, 500)
        self.root.configure(bg="#0a0a0c")

        self.pinned = False
        self.active_tab = "pending"
        self.lan_url = f"http://{get_lan_ip()}:8055"
        self.state = {}

        self._build_ui()
        run_ulife_sync(user_id=1, trigger_source="windows_app_open", simulate_mode="normal")
        self.refresh_data()

        self.root.after(15000, self._auto_refresh)
        self.root.after(900000, self._periodic_15min_sync)

    def _build_ui(self):
        # Top minimalist bar
        top = tk.Frame(self.root, bg="#0a0a0c", padx=20, pady=16)
        top.pack(fill=tk.X)

        self.lbl_sync = tk.Label(
            top,
            text="● Ulife sincronizado",
            font=("Segoe UI Semibold", 9),
            bg="#131316",
            fg="#34d399",
            padx=10,
            pady=4
        )
        self.lbl_sync.pack(side=tk.LEFT)

        actions = tk.Frame(top, bg="#0a0a0c")
        actions.pack(side=tk.RIGHT)

        self._btn(actions, "Atualizar", self.sync_now).pack(side=tk.LEFT, padx=3)
        self._btn(actions, "Fixar", self.toggle_pin).pack(side=tk.LEFT, padx=3)
        self._btn(actions, "Web/Android", lambda: webbrowser.open("http://127.0.0.1:8055"), bg="#6366f1").pack(side=tk.LEFT, padx=3)

        # Clean Hero Header
        hero = tk.Frame(self.root, bg="#0a0a0c", padx=22)
        hero.pack(fill=tk.X)

        tk.Label(hero, text="Prazos Ulife", font=("Segoe UI Semibold", 9), bg="#0a0a0c", fg="#a5b4fc").pack(anchor="w")
        tk.Label(hero, text="Próximos 7 dias", font=("Segoe UI", 22, "bold"), bg="#0a0a0c", fg="#f5f5f7").pack(anchor="w")
        self.lbl_sub = tk.Label(hero, text="Carregando entregas...", font=("Segoe UI", 10), bg="#0a0a0c", fg="#a1a1aa")
        self.lbl_sub.pack(anchor="w", pady=(2, 14))

        # Minimal Segmented Tabs
        seg = tk.Frame(self.root, bg="#131316", padx=4, pady=4)
        seg.pack(fill=tk.X, padx=20, pady=(0, 14))

        self.btn_tab_p = tk.Button(seg, text="Pendentes", command=lambda: self.set_tab("pending"),
                                   bg="#1e1e24", fg="#f5f5f7", relief=tk.FLAT, font=("Segoe UI Semibold", 9), pady=6, cursor="hand2")
        self.btn_tab_p.pack(side=tk.LEFT, fill=tk.X, expand=True)

        self.btn_tab_a = tk.Button(seg, text="Avisos (24h / 2h)", command=lambda: self.set_tab("alerts"),
                                   bg="#131316", fg="#a1a1aa", relief=tk.FLAT, font=("Segoe UI Semibold", 9), pady=6, cursor="hand2")
        self.btn_tab_a.pack(side=tk.LEFT, fill=tk.X, expand=True)

        # Scrollable Clean Card List
        container = tk.Frame(self.root, bg="#0a0a0c")
        container.pack(fill=tk.BOTH, expand=True, padx=20)

        self.canvas = tk.Canvas(container, bg="#0a0a0c", highlightthickness=0)
        self.scrollbar = tk.Scrollbar(container, orient="vertical", command=self.canvas.yview)
        self.list_frame = tk.Frame(self.canvas, bg="#0a0a0c")

        self.list_frame.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas_win = self.canvas.create_window((0, 0), window=self.list_frame, anchor="nw")
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfig(self.canvas_win, width=e.width))

        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        # Subtle Footer with Android Wi-Fi Address
        foot = tk.Frame(self.root, bg="#0a0a0c", padx=20, pady=12)
        foot.pack(fill=tk.X, side=tk.BOTTOM)
        tk.Label(
            foot,
            text=f"Android (Wi-Fi): {self.lan_url}",
            font=("Segoe UI", 9),
            bg="#0a0a0c",
            fg="#63636e"
        ).pack(side=tk.LEFT)

    def _btn(self, parent, text, cmd, bg="#131316"):
        return tk.Button(
            parent, text=text, command=cmd, bg=bg, fg="#f5f5f7",
            activebackground="#4f46e5", activeforeground="#fff",
            relief=tk.FLAT, font=("Segoe UI Semibold", 8), padx=9, pady=4, cursor="hand2"
        )

    def set_tab(self, tab):
        self.active_tab = tab
        self.btn_tab_p.configure(bg="#1e1e24" if tab == "pending" else "#131316", fg="#f5f5f7" if tab == "pending" else "#a1a1aa")
        self.btn_tab_a.configure(bg="#1e1e24" if tab == "alerts" else "#131316", fg="#f5f5f7" if tab == "alerts" else "#a1a1aa")
        self.render_list()

    def refresh_data(self):
        self.state = get_dashboard_state(user_id=1)
        if not self.state:
            return
        sum_d = self.state["summary"]
        p7 = self.state["pending_7days"]
        hhmm = (sum_d["last_sync"] or "")[11:16] or "agora"
        self.lbl_sync.configure(text=f"● Atualizado às {hhmm}")

        if not p7:
            self.lbl_sub.configure(text="Tudo em dia nos próximos 7 dias.")
        else:
            self.lbl_sub.configure(text=f"{len(p7)} pendentes · próxima em {p7[0]['countdown_text']}")
        self.render_list()

    def render_list(self):
        for w in self.list_frame.winfo_children():
            w.destroy()

        if self.active_tab == "pending":
            items = self.state.get("pending_7days", [])
            if not items:
                tk.Label(self.list_frame, text="Nenhuma pendência nos próximos 7 dias.", font=("Segoe UI", 10), bg="#0a0a0c", fg="#a1a1aa", pady=30).pack()
                return

            for act in items:
                card = tk.Frame(self.list_frame, bg="#131316", padx=14, pady=12)
                card.pack(fill=tk.X, pady=(0, 8))

                top_row = tk.Frame(card, bg="#131316")
                top_row.pack(fill=tk.X)

                tk.Label(top_row, text=act["title"], font=("Segoe UI Semibold", 10), bg="#131316", fg="#f5f5f7", wraplength=280, justify="left").pack(side=tk.LEFT, anchor="w")

                urg_color = "#f87171" if act["urgency_level"] in ("critical", "overdue") else ("#fbbf24" if act["urgency_level"] == "warning" else "#a1a1aa")
                tk.Label(top_row, text=act["countdown_text"], font=("Segoe UI Semibold", 8), bg="#1e1e24", fg=urg_color, padx=7, pady=2).pack(side=tk.RIGHT, anchor="ne")

                tk.Label(card, text=f"{act['course_name']}  ·  {act['due_formatted']}", font=("Segoe UI", 8), bg="#131316", fg="#a1a1aa", wraplength=370, justify="left").pack(anchor="w", pady=(4, 8))

                btn_row = tk.Frame(card, bg="#131316")
                btn_row.pack(fill=tk.X)
                self._btn(btn_row, "✓ Confirmar Entrega", lambda aid=act["id"]: self.confirm_done(aid), bg="#064e3b").pack(side=tk.LEFT, padx=(0, 6))
                self._btn(btn_row, "Abrir no Ulife ↗", lambda url=act["activity_url"]: webbrowser.open(url), bg="#1e1e24").pack(side=tk.LEFT)
        else:
            alerts = self.state.get("active_alerts", []) + self.state.get("cancelled_alerts", [])
            for al in alerts:
                card = tk.Frame(self.list_frame, bg="#131316", padx=14, pady=10)
                card.pack(fill=tk.X, pady=(0, 7))
                is_can = al["status"].startswith("cancelled")
                tk.Label(card, text=al["activity_title"], font=("Segoe UI Semibold", 9), bg="#131316", fg="#63636e" if is_can else "#f5f5f7", wraplength=370, justify="left").pack(anchor="w")
                status_txt = "Cancelado pós-entrega" if is_can else f"Agendado para {al['scheduled_formatted']}"
                tk.Label(card, text=f"{al['label']}  ·  {status_txt}", font=("Segoe UI", 8), bg="#131316", fg="#34d399" if is_can else "#a5b4fc").pack(anchor="w", pady=(2, 0))

    def confirm_done(self, act_id):
        res = update_activity_delivery_status(act_id, "confirmed", user_id=1)
        self.refresh_data()
        messagebox.showinfo("Prazos Ulife", res["message"])

    def sync_now(self):
        run_ulife_sync(user_id=1, trigger_source="windows_manual", simulate_mode="normal")
        self.refresh_data()

    def toggle_pin(self):
        self.pinned = not self.pinned
        self.root.attributes("-topmost", self.pinned)

    def _auto_refresh(self):
        self.refresh_data()
        self.root.after(15000, self._auto_refresh)

    def _periodic_15min_sync(self):
        run_ulife_sync(user_id=1, trigger_source="windows_periodic_15min", simulate_mode="normal")
        self.refresh_data()
        self.root.after(900000, self._periodic_15min_sync)


def main():
    init_db()
    export_orange_csv()
    start_embedded_cloud_server(port=8055)
    root = tk.Tk()
    PrazosUlifeCleanWindowsApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
