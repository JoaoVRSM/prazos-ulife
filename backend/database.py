import sqlite3
import os
from datetime import datetime, timedelta
from typing import Dict

DIRETORIO_BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIRETORIO_DADOS = os.path.join(DIRETORIO_BASE, "data")
os.makedirs(DIRETORIO_DADOS, exist_ok=True)
CAMINHO_BANCO = os.path.join(DIRETORIO_DADOS, "prazos_ulife.db")


def obter_conexao() -> sqlite3.Connection:
    """Abre uma conexão SQLite com retorno de linhas em formato de dicionário e modo WAL."""
    conn = sqlite3.connect(CAMINHO_BANCO, timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def inicializar_banco() -> None:
    """Cria as tabelas do banco de dados e popula os dados iniciais do piloto A3, se necessário."""
    conn = obter_conexao()
    cur = conn.cursor()

    cur.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        ra_login TEXT NOT NULL UNIQUE,
        institution TEXT NOT NULL,
        auth_token_masked TEXT,
        sync_interval_min INTEGER DEFAULT 5,
        notify_24h INTEGER DEFAULT 1,
        notify_2h INTEGER DEFAULT 1,
        apple_reminders_sync INTEGER DEFAULT 1,
        android_widget_enabled INTEGER DEFAULT 1,
        windows_tray_enabled INTEGER DEFAULT 1,
        retention_days INTEGER DEFAULT 90,
        prior_late_rate REAL DEFAULT 0.22,
        session_state TEXT DEFAULT 'valid',
        created_at TEXT NOT NULL
    )
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS activities (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        activity_code TEXT NOT NULL,
        user_id INTEGER NOT NULL,
        title TEXT NOT NULL,
        course_name TEXT NOT NULL,
        activity_type TEXT NOT NULL,
        due_date TEXT NOT NULL,
        delivery_status TEXT NOT NULL,
        activity_url TEXT NOT NULL,
        simultaneous_tasks INTEGER DEFAULT 2,
        alert_lead_hours INTEGER DEFAULT 24,
        last_checked_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        UNIQUE(activity_code, user_id),
        FOREIGN KEY(user_id) REFERENCES users(id)
    )
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS scheduled_alerts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        activity_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        alert_type TEXT NOT NULL,
        label TEXT NOT NULL,
        scheduled_for TEXT NOT NULL,
        status TEXT NOT NULL,
        cancel_reason TEXT,
        updated_at TEXT NOT NULL,
        UNIQUE(activity_id, alert_type),
        FOREIGN KEY(activity_id) REFERENCES activities(id),
        FOREIGN KEY(user_id) REFERENCES users(id)
    )
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS sync_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        synced_at TEXT NOT NULL,
        trigger_source TEXT NOT NULL,
        status TEXT NOT NULL,
        latency_ms INTEGER NOT NULL,
        items_checked INTEGER NOT NULL,
        pending_7days_count INTEGER NOT NULL,
        alerts_scheduled INTEGER NOT NULL,
        alerts_cancelled INTEGER NOT NULL,
        message TEXT NOT NULL,
        FOREIGN KEY(user_id) REFERENCES users(id)
    )
    """)

    conn.commit()

    cur.execute("SELECT COUNT(*) as cnt FROM users")
    if cur.fetchone()["cnt"] == 0:
        popular_dados_iniciais(conn)
    else:
        # Garante que os avisos existentes estejam reconciliados com as regras atuais
        reconciliar_todos_avisos(conn)

    conn.close()


def reconciliar_todos_avisos(conn: sqlite3.Connection) -> None:
    """Reconcilia os avisos de 24h e 2h de todas as atividades do usuário padrão."""
    cur = conn.cursor()
    agora_iso = datetime.now().isoformat(timespec="seconds")
    cur.execute("SELECT * FROM users WHERE id = 1")
    linha_usuario = cur.fetchone()
    if not linha_usuario:
        return
    usuario = dict(linha_usuario)
    cur.execute("SELECT * FROM activities WHERE user_id = 1")
    for atividade in cur.fetchall():
        prazo_dt = datetime.fromisoformat(atividade["due_date"])
        reconciliar_avisos_atividade(
            cur,
            atividade["id"],
            1,
            prazo_dt,
            atividade["delivery_status"],
            agora_iso,
            notificar_24h=bool(usuario.get("notify_24h", 1)),
            notificar_2h=bool(usuario.get("notify_2h", 1)),
        )
    conn.commit()


def popular_dados_iniciais(conn: sqlite3.Connection) -> None:
    """Insere o usuário piloto (Eduardo) e atividades de exemplo para demonstração do Projeto A3."""
    agora = datetime.now()
    agora_iso = agora.isoformat(timespec="seconds")
    cur = conn.cursor()

    cur.execute("""
    INSERT INTO users (
        id, name, ra_login, institution, auth_token_masked,
        sync_interval_min, notify_24h, notify_2h,
        apple_reminders_sync, android_widget_enabled, windows_tray_enabled,
        retention_days, prior_late_rate, session_state, created_at
    ) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        "Eduardo (Aluno Piloto A3)",
        "12524109821@ulife.com.br",
        "Ecossistema Ânima · Ulife",
        "AES256::ULIFE-SSO-TOKEN-****9821",
        5, 1, 1, 1, 1, 1, 90, 0.22, "valid", agora_iso
    ))
    user_id = cur.lastrowid

    atividades_exemplo = [
        {
            "codigo": "ULIFE-2026-A3-01",
            "titulo": "Entrega Final Projeto A3 — Diagnóstico e Transformação Digital",
            "disciplina": "UC Exploração Digital e Fundamentos Tecnológicos",
            "tipo": "Projeto A3",
            "horas_para_vencer": 19,
            "estado": "pending",
            "url": "https://www.ulife.com.br/student/activity/ULIFE-2026-A3-01",
            "tarefas_simultaneas": 4,
            "antecedencia_horas": 24
        },
        {
            "codigo": "ULIFE-2026-PRV-02",
            "titulo": "Avaliação A1 Online — Arquitetura em Nuvem e Dados",
            "disciplina": "UC Exploração Digital e Fundamentos Tecnológicos",
            "tipo": "Prova",
            "horas_para_vencer": 52,
            "estado": "pending",
            "url": "https://www.ulife.com.br/student/assessment/ULIFE-2026-PRV-02",
            "tarefas_simultaneas": 4,
            "antecedencia_horas": 24
        },
        {
            "codigo": "ULIFE-2026-ATV-03",
            "titulo": "Lista Prática 04 — Árvores de Decisão no Orange",
            "disciplina": "UC Análise de Dados e Machine Learning",
            "tipo": "Atividade",
            "horas_para_vencer": 96,
            "estado": "pending",
            "url": "https://www.ulife.com.br/student/activity/ULIFE-2026-ATV-03",
            "tarefas_simultaneas": 3,
            "antecedencia_horas": 24
        },
        {
            "codigo": "ULIFE-2026-QUIZ-04",
            "titulo": "Quiz Semanal — Modelagem de Processos AS-IS e TO-BE",
            "disciplina": "UC Gestão de Processos e Inovação",
            "tipo": "Quiz",
            "horas_para_vencer": 138,
            "estado": "pending",
            "url": "https://www.ulife.com.br/student/quiz/ULIFE-2026-QUIZ-04",
            "tarefas_simultaneas": 2,
            "antecedencia_horas": 24
        },
        {
            "codigo": "ULIFE-2026-ATV-05",
            "titulo": "Questionário Diagnóstico — Protótipo Prazos Ulife 1.1.1",
            "disciplina": "UC Exploração Digital e Fundamentos Tecnológicos",
            "tipo": "Atividade",
            "horas_para_vencer": -18,
            "estado": "confirmed",
            "url": "https://www.ulife.com.br/student/activity/ULIFE-2026-ATV-05",
            "tarefas_simultaneas": 2,
            "antecedencia_horas": 24
        },
        {
            "codigo": "ULIFE-2026-FOR-06",
            "titulo": "Fórum Temático — Governança, LGPD e Segurança em Nuvem",
            "disciplina": "UC Segurança da Informação",
            "tipo": "Fórum",
            "horas_para_vencer": 240,
            "estado": "pending",
            "url": "https://www.ulife.com.br/student/forum/ULIFE-2026-FOR-06",
            "tarefas_simultaneas": 1,
            "antecedencia_horas": 24
        }
    ]

    for item in atividades_exemplo:
        prazo_dt = agora + timedelta(hours=item["horas_para_vencer"])
        prazo_iso = prazo_dt.isoformat(timespec="minutes")
        cur.execute("""
        INSERT INTO activities (
            activity_code, user_id, title, course_name, activity_type,
            due_date, delivery_status, activity_url, simultaneous_tasks,
            alert_lead_hours, last_checked_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            item["codigo"], user_id, item["titulo"], item["disciplina"], item["tipo"],
            prazo_iso, item["estado"], item["url"], item["tarefas_simultaneas"],
            item["antecedencia_horas"], agora_iso, agora_iso
        ))
        atividade_id = cur.lastrowid
        reconciliar_avisos_atividade(cur, atividade_id, user_id, prazo_dt, item["estado"], agora_iso)

    registros_historicos = [
        (agora - timedelta(minutes=30), "ciclo_15min", "success", 340, 6, 4, 7, 2,
         "Sincronização concluída: 4 pendências críticas nos próximos 7 dias."),
        (agora - timedelta(minutes=15), "retorno_repouso", "success", 285, 6, 4, 7, 2,
         "Retorno do repouso: prazos e estados conferidos no Ulife sem divergências."),
        (agora - timedelta(minutes=5), "nuvem_5min", "success", 242, 6, 4, 7, 2,
         "Serviço em nuvem (ciclo 5 min): lista Ulife · Avisos sincronizada nos dispositivos.")
    ]
    for dt_log, origem, status_log, latencia, verificados, pend7, agendados, cancelados, msg in registros_historicos:
        cur.execute("""
        INSERT INTO sync_logs (
            user_id, synced_at, trigger_source, status, latency_ms,
            items_checked, pending_7days_count, alerts_scheduled, alerts_cancelled, message
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (user_id, dt_log.isoformat(timespec="seconds"), origem, status_log, latencia, verificados, pend7, agendados, cancelados, msg))

    conn.commit()


def reconciliar_avisos_atividade(
    cur: sqlite3.Cursor,
    activity_id: int,
    user_id: int,
    due_dt: datetime,
    delivery_status: str,
    now_iso: str,
    notificar_24h: bool = True,
    notificar_2h: bool = True,
) -> Dict[str, int]:
    """
    Gerencia os dois lembretes auxiliares na lista 'Ulife · Avisos' (24h antes e 2h antes):
    - Cancela automaticamente após entrega confirmada ou vencimento.
    - Diferencia avisos dentro da janela de 7 dias ('scheduled' ou 'sent')
      daqueles fora da janela ('queued_outside_window') ou desativados pelo usuário.
    """
    agora = datetime.fromisoformat(now_iso)
    limite_7dias = agora + timedelta(days=7)

    especificacoes_avisos = [
        ("24h_before", "Aviso 24h antes", due_dt - timedelta(hours=24), notificar_24h),
        ("2h_before", "Aviso 2h antes", due_dt - timedelta(hours=2), notificar_2h),
    ]
    qtd_agendados = 0
    qtd_cancelados = 0

    for tipo_aviso, rotulo, aviso_dt, ativo in especificacoes_avisos:
        if delivery_status in ("confirmed", "submitted"):
            status_aviso = "cancelled_by_delivery"
            motivo = "Removido automaticamente após confirmação de entrega no Ulife"
            qtd_cancelados += 1
        elif delivery_status == "overdue" or due_dt < agora:
            status_aviso = "cancelled_by_expiry"
            motivo = "Removido da fila ativa após vencimento do prazo oficial"
            qtd_cancelados += 1
        elif not ativo:
            status_aviso = "disabled_by_user"
            motivo = "Desativado nas preferências de notificação do aluno"
        elif due_dt > limite_7dias:
            status_aviso = "queued_outside_window"
            motivo = "Aguardando atividade entrar na janela dos próximos 7 dias"
        elif aviso_dt <= agora:
            status_aviso = "sent"
            motivo = "Alerta antecipado já disparado aos dispositivos autorizados"
        else:
            status_aviso = "scheduled"
            motivo = "Programado na lista auxiliar Ulife · Avisos"
            qtd_agendados += 1

        cur.execute("""
        INSERT INTO scheduled_alerts (
            activity_id, user_id, alert_type, label, scheduled_for, status, cancel_reason, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(activity_id, alert_type) DO UPDATE SET
            label=excluded.label,
            scheduled_for=excluded.scheduled_for,
            status=excluded.status,
            cancel_reason=excluded.cancel_reason,
            updated_at=excluded.updated_at
        """, (
            activity_id, user_id, tipo_aviso, rotulo,
            aviso_dt.isoformat(timespec="minutes"), status_aviso, motivo, now_iso
        ))

    return {"scheduled": qtd_agendados, "cancelled": qtd_cancelados}


# Aliases de compatibilidade para importações existentes
DATA_DIR = DIRETORIO_DADOS
get_connection = obter_conexao
init_db = inicializar_banco
seed_initial_data = popular_dados_iniciais
_reconcile_alerts_for_activity = reconciliar_avisos_atividade
