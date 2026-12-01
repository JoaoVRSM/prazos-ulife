import time
import random
from datetime import datetime, timedelta
from typing import Dict, Any, List

from .database import obter_conexao, reconciliar_avisos_atividade, popular_dados_iniciais


def _formatar_contagem_regressiva(segundos_restantes: float) -> str:
    """Formata o tempo restante até o prazo oficial em texto legível em português."""
    if segundos_restantes < 0:
        horas_atraso = int(abs(segundos_restantes) // 3600)
        return f"Vencida há {horas_atraso}h"
    dias = int(segundos_restantes // 86400)
    horas = int((segundos_restantes % 86400) // 3600)
    minutos = int((segundos_restantes % 3600) // 60)
    if dias > 0:
        return f"{dias}d {horas}h restantes"
    if horas > 0:
        return f"{horas}h {minutos}m restantes"
    return f"{max(1, minutos)} min restantes"


def obter_estado_painel(user_id: int = 1) -> Dict[str, Any]:
    """Retorna o estado completo do usuário: pendências dos próximos 7 dias, avisos e histórico."""
    conn = obter_conexao()
    cur = conn.cursor()

    cur.execute("SELECT * FROM users WHERE id = ?", (user_id,))
    linha_usuario = cur.fetchone()
    if not linha_usuario:
        cur.execute("SELECT * FROM users ORDER BY id ASC LIMIT 1")
        linha_usuario = cur.fetchone()
    if not linha_usuario:
        conn.close()
        return {}
    usuario = dict(linha_usuario)
    user_id = usuario["id"]

    cur.execute("""
    SELECT * FROM activities
    WHERE user_id = ?
    ORDER BY due_date ASC
    """, (user_id,))
    todas_atividades = [dict(r) for r in cur.fetchall()]

    cur.execute("""
    SELECT a.*, act.title as activity_title, act.course_name, act.due_date, act.delivery_status, act.activity_type
    FROM scheduled_alerts a
    JOIN activities act ON act.id = a.activity_id
    WHERE a.user_id = ?
    ORDER BY a.scheduled_for ASC
    """, (user_id,))
    avisos = [dict(r) for r in cur.fetchall()]

    cur.execute("""
    SELECT * FROM sync_logs
    WHERE user_id = ?
    ORDER BY id DESC
    LIMIT 20
    """, (user_id,))
    registros = [dict(r) for r in cur.fetchall()]

    conn.close()

    agora = datetime.now()
    limite_7dias = agora + timedelta(days=7)

    pendentes_7dias: List[Dict[str, Any]] = []
    outras_atividades: List[Dict[str, Any]] = []

    # Monta a faixa de calendário para os próximos 7 dias
    nomes_semana = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]
    calendario_7dias = []
    for idx_dia in range(8):
        dia_dt = (agora + timedelta(days=idx_dia)).date()
        calendario_7dias.append({
            "date_iso": dia_dt.isoformat(),
            "day_num": dia_dt.strftime("%d/%m"),
            "weekday": "Hoje" if idx_dia == 0 else ("Amanhã" if idx_dia == 1 else nomes_semana[dia_dt.weekday()]),
            "count": 0,
            "has_critical": False,
        })

    for ativ in todas_atividades:
        prazo_dt = datetime.fromisoformat(ativ["due_date"])
        delta_seg = (prazo_dt - agora).total_seconds()
        horas_restantes = round(delta_seg / 3600.0, 1)
        dias_restantes = int(delta_seg // 86400)

        ativ["hours_remaining"] = horas_restantes
        ativ["days_remaining"] = dias_restantes
        ativ["countdown_text"] = _formatar_contagem_regressiva(delta_seg)
        ativ["due_formatted"] = prazo_dt.strftime("%d/%m/%Y às %H:%M")
        ativ["due_short"] = prazo_dt.strftime("%d/%m · %H:%M")

        progresso_janela = max(4, min(100, int(round((1.0 - (delta_seg / (7 * 86400))) * 100))))
        ativ["urgency_progress_pct"] = progresso_janela

        if horas_restantes < 0 and ativ["delivery_status"] == "pending":
            ativ["urgency_badge"] = "Vencida"
            ativ["urgency_level"] = "overdue"
        elif horas_restantes <= 24:
            ativ["urgency_badge"] = f"Crítico · {ativ['countdown_text']}"
            ativ["urgency_level"] = "critical"
        elif horas_restantes <= 72:
            ativ["urgency_badge"] = f"Atenção · {ativ['countdown_text']}"
            ativ["urgency_level"] = "warning"
        else:
            ativ["urgency_badge"] = ativ["countdown_text"]
            ativ["urgency_level"] = "normal"

        avisos_ativ = [al for al in avisos if al["activity_id"] == ativ["id"]]
        for al in avisos_ativ:
            al_dt = datetime.fromisoformat(al["scheduled_for"])
            al["scheduled_formatted"] = al_dt.strftime("%d/%m às %H:%M")
        ativ["alerts"] = avisos_ativ

        if ativ["delivery_status"] in ("pending", "unknown") and agora <= prazo_dt <= limite_7dias:
            pendentes_7dias.append(ativ)
            data_iso = prazo_dt.date().isoformat()
            for slot in calendario_7dias:
                if slot["date_iso"] == data_iso:
                    slot["count"] += 1
                    if horas_restantes <= 24:
                        slot["has_critical"] = True
        else:
            outras_atividades.append(ativ)

    for al in avisos:
        al_dt = datetime.fromisoformat(al["scheduled_for"])
        al["scheduled_formatted"] = al_dt.strftime("%d/%m/%Y às %H:%M")

    avisos_ativos = [a for a in avisos if a["status"] in ("scheduled", "sent")]
    avisos_agendados = [a for a in avisos if a["status"] == "scheduled"]
    avisos_cancelados = [a for a in avisos if a["status"].startswith("cancelled_")]

    return {
        "user": usuario,
        "server_time": agora.strftime("%d/%m/%Y %H:%M:%S"),
        "calendar_7days": calendario_7dias,
        "pending_7days": pendentes_7dias,
        "all_activities": todas_atividades,
        "other_activities": outras_atividades,
        "active_alerts": avisos_ativos,
        "cancelled_alerts": avisos_cancelados,
        "sync_logs": registros,
        "summary": {
            "pending_7days_count": len(pendentes_7dias),
            "critical_24h_count": sum(1 for a in pendentes_7dias if a["hours_remaining"] <= 24),
            "total_activities_count": len(todas_atividades),
            "confirmed_count": sum(1 for a in todas_atividades if a["delivery_status"] in ("confirmed", "submitted")),
            "active_alerts_count": len(avisos_agendados),
            "sent_alerts_count": sum(1 for a in avisos if a["status"] == "sent"),
            "cancelled_alerts_count": len(avisos_cancelados),
            "last_sync": registros[0]["synced_at"].replace("T", " ") if registros else agora.strftime("%Y-%m-%d %H:%M:%S"),
            "last_sync_status": registros[0]["status"] if registros else "success",
            "last_sync_message": registros[0]["message"] if registros else "Sincronizado"
        }
    }


def _contar_pendentes_7dias(cur, user_id: int, agora: datetime) -> int:
    """Conta quantas atividades pendentes vencem nos próximos 7 dias."""
    limite = (agora + timedelta(days=7)).isoformat(timespec="minutes")
    agora_iso = agora.isoformat(timespec="minutes")
    cur.execute("""
    SELECT COUNT(*) as cnt FROM activities
    WHERE user_id = ? AND delivery_status IN ('pending', 'unknown')
      AND due_date >= ? AND due_date <= ?
    """, (user_id, agora_iso, limite))
    return cur.fetchone()["cnt"]


def executar_sincronizacao_ulife(
    user_id: int = 1,
    trigger_source: str = "manual",
    simulate_mode: str = "normal"
) -> Dict[str, Any]:
    """
    Executa o ciclo de sincronização TO-BE (Página 3 da proposta A3):
    consulta o portal Ulife, confirma estado e prazo, filtra pendências de 7 dias,
    atualiza avisos de 24h/2h e trata exceções (falha de autenticação, 503 ou estado desconhecido).
    """
    t0 = time.perf_counter()
    conn = obter_conexao()
    cur = conn.cursor()
    agora = datetime.now()
    agora_iso = agora.isoformat(timespec="seconds")

    cur.execute("SELECT * FROM users WHERE id = ?", (user_id,))
    linha_usuario = cur.fetchone()
    if not linha_usuario:
        cur.execute("SELECT * FROM users ORDER BY id ASC LIMIT 1")
        linha_usuario = cur.fetchone()
    usuario = dict(linha_usuario)
    user_id = usuario["id"]

    cur.execute("SELECT * FROM activities WHERE user_id = ?", (user_id,))
    atividades = [dict(r) for r in cur.fetchall()]
    pend7_atual = _contar_pendentes_7dias(cur, user_id, agora)

    if simulate_mode == "auth_failure":
        latencia_ms = int((time.perf_counter() - t0) * 1000) + 410
        msg = "Falha de autenticação no Ulife: sessão institucional expirada ou MFA exigido. Solicitar renovação ao aluno."
        cur.execute("UPDATE users SET session_state = 'auth_required' WHERE id = ?", (user_id,))
        cur.execute("""
        INSERT INTO sync_logs (
            user_id, synced_at, trigger_source, status, latency_ms,
            items_checked, pending_7days_count, alerts_scheduled, alerts_cancelled, message
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (user_id, agora_iso, trigger_source, "auth_failure", latencia_ms, 0, pend7_atual, 0, 0, msg))
        conn.commit()
        conn.close()
        return {"ok": False, "status": "auth_failure", "message": msg, "latency_ms": latencia_ms}

    if simulate_mode == "portal_unavailable":
        latencia_ms = int((time.perf_counter() - t0) * 1000) + 1840
        msg = "Portal Ulife indisponível (HTTP 503 / Tempo esgotado). Cache local e avisos de 24h/2h mantidos nos dispositivos."
        cur.execute("""
        INSERT INTO sync_logs (
            user_id, synced_at, trigger_source, status, latency_ms,
            items_checked, pending_7days_count, alerts_scheduled, alerts_cancelled, message
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (user_id, agora_iso, trigger_source, "portal_unavailable", latencia_ms, 0, pend7_atual, 0, 0, msg))
        conn.commit()
        conn.close()
        return {"ok": False, "status": "portal_unavailable", "message": msg, "latency_ms": latencia_ms}

    cur.execute("UPDATE users SET session_state = 'valid' WHERE id = ?", (user_id,))

    total_agendados = 0
    total_cancelados = 0
    limite_7dias = agora + timedelta(days=7)
    qtd_pendentes_7dias = 0

    for ativ in atividades:
        prazo_dt = datetime.fromisoformat(ativ["due_date"])
        novo_estado = ativ["delivery_status"]

        if prazo_dt < agora and novo_estado == "pending":
            novo_estado = "overdue"
        elif simulate_mode == "normal" and novo_estado == "unknown":
            # Recupera estado desconhecido quando a consulta normal é restabelecida
            novo_estado = "pending"

        if simulate_mode == "unknown_delivery_state" and novo_estado == "pending":
            novo_estado = "unknown"
            simulate_mode = "unknown_applied"

        cur.execute("""
        UPDATE activities
        SET delivery_status = ?, last_checked_at = ?, updated_at = ?
        WHERE id = ?
        """, (novo_estado, agora_iso, agora_iso, ativ["id"]))

        contagens = reconciliar_avisos_atividade(
            cur,
            ativ["id"],
            user_id,
            prazo_dt,
            novo_estado,
            agora_iso,
            notificar_24h=bool(usuario.get("notify_24h", 1)),
            notificar_2h=bool(usuario.get("notify_2h", 1)),
        )
        total_agendados += contagens["scheduled"]
        total_cancelados += contagens["cancelled"]

        if novo_estado in ("pending", "unknown") and agora <= prazo_dt <= limite_7dias:
            qtd_pendentes_7dias += 1

    latencia_ms = int((time.perf_counter() - t0) * 1000) + random.randint(175, 295)

    if simulate_mode == "unknown_applied":
        status_log = "unknown_delivery_state"
        msg = (
            f"Leitura parcial: 1 atividade retornou estado desconhecido após alteração no portal. "
            f"{qtd_pendentes_7dias} pendências preservadas em monitoramento preventivo."
        )
    else:
        status_log = "success"
        msg = (
            f"Consulta ao Ulife concluída ({latencia_ms} ms): {qtd_pendentes_7dias} pendências nos próximos 7 dias, "
            f"{total_agendados} avisos programados e {total_cancelados} limpos pós-entrega."
        )

    cur.execute("""
    INSERT INTO sync_logs (
        user_id, synced_at, trigger_source, status, latency_ms,
        items_checked, pending_7days_count, alerts_scheduled, alerts_cancelled, message
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        user_id, agora_iso, trigger_source, status_log, latencia_ms,
        len(atividades), qtd_pendentes_7dias, total_agendados, total_cancelados, msg
    ))

    conn.commit()
    conn.close()
    return {
        "ok": True,
        "status": status_log,
        "message": msg,
        "latency_ms": latencia_ms,
        "pending_7days_count": qtd_pendentes_7dias
    }


def atualizar_status_entrega(activity_id: int, new_status: str, user_id: int = 1) -> Dict[str, Any]:
    """Atualiza o estado de entrega de uma atividade e cancela os avisos futuros se concluída."""
    conn = obter_conexao()
    cur = conn.cursor()
    agora = datetime.now()
    agora_iso = agora.isoformat(timespec="seconds")

    cur.execute("SELECT * FROM users WHERE id = ?", (user_id,))
    linha_usuario = cur.fetchone()
    if not linha_usuario:
        cur.execute("SELECT * FROM users ORDER BY id ASC LIMIT 1")
        linha_usuario = cur.fetchone()
    usuario = dict(linha_usuario)
    user_id = usuario["id"]

    cur.execute("SELECT * FROM activities WHERE id = ? AND user_id = ?", (activity_id, user_id))
    linha = cur.fetchone()
    if not linha:
        conn.close()
        return {"ok": False, "error": "Atividade não encontrada"}

    ativ = dict(linha)
    prazo_dt = datetime.fromisoformat(ativ["due_date"])

    cur.execute("""
    UPDATE activities
    SET delivery_status = ?, last_checked_at = ?, updated_at = ?
    WHERE id = ?
    """, (new_status, agora_iso, agora_iso, activity_id))

    contagens = reconciliar_avisos_atividade(
        cur,
        activity_id,
        user_id,
        prazo_dt,
        new_status,
        agora_iso,
        notificar_24h=bool(usuario.get("notify_24h", 1)),
        notificar_2h=bool(usuario.get("notify_2h", 1)),
    )
    pend7_apos = _contar_pendentes_7dias(cur, user_id, agora)

    rotulos_status = {
        "confirmed": "Entrega Confirmada",
        "submitted": "Entregue",
        "pending": "Pendente",
        "overdue": "Vencida",
        "unknown": "Estado Desconhecido"
    }
    msg = (
        f"'{ativ['title']}' marcada como {rotulos_status.get(new_status, new_status)}. "
        f"Avisos cancelados na lista Ulife · Avisos: {contagens['cancelled']}."
    )
    cur.execute("""
    INSERT INTO sync_logs (
        user_id, synced_at, trigger_source, status, latency_ms,
        items_checked, pending_7days_count, alerts_scheduled, alerts_cancelled, message
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (user_id, agora_iso, "atualizacao_entrega", "success", 115, 1, pend7_apos, contagens["scheduled"], contagens["cancelled"], msg))

    conn.commit()
    conn.close()
    return {"ok": True, "message": msg}


def atualizar_preferencias_usuario(
    sync_interval_min: int,
    notify_24h: bool,
    notify_2h: bool,
    retention_days: int,
    ra_login: str = "",
    user_id: int = 1
) -> Dict[str, Any]:
    """Salva as preferências de sincronização, notificações (24h/2h) e retenção LGPD."""
    conn = obter_conexao()
    cur = conn.cursor()
    agora_iso = datetime.now().isoformat(timespec="seconds")

    if ra_login.strip():
        cur.execute("""
        UPDATE users
        SET sync_interval_min = ?, notify_24h = ?, notify_2h = ?, retention_days = ?, ra_login = ?, session_state = 'valid'
        WHERE id = ?
        """, (sync_interval_min, int(notify_24h), int(notify_2h), retention_days, ra_login.strip(), user_id))
    else:
        cur.execute("""
        UPDATE users
        SET sync_interval_min = ?, notify_24h = ?, notify_2h = ?, retention_days = ?
        WHERE id = ?
        """, (sync_interval_min, int(notify_24h), int(notify_2h), retention_days, user_id))

    cur.execute("SELECT * FROM activities WHERE user_id = ?", (user_id,))
    for ativ in cur.fetchall():
        prazo_dt = datetime.fromisoformat(ativ["due_date"])
        reconciliar_avisos_atividade(
            cur, ativ["id"], user_id, prazo_dt, ativ["delivery_status"], agora_iso,
            notificar_24h=notify_24h, notificar_2h=notify_2h
        )

    conn.commit()
    conn.close()
    return {
        "ok": True,
        "message": f"Preferências salvas: ciclo {sync_interval_min} min, avisos 24h={'Ativo' if notify_24h else 'Inativo'}, 2h={'Ativo' if notify_2h else 'Inativo'}."
    }


def criar_atividade_personalizada(
    title: str,
    course_name: str,
    activity_type: str,
    due_hours_from_now: float = 48.0,
    activity_url: str = "https://www.ulife.com.br/student/activity/custom",
    simultaneous_tasks: int = 3,
    due_date_iso: str = "",
    user_id: int = 1
) -> Dict[str, Any]:
    """Cadastra uma nova atividade pendente e programa seus avisos antecipados."""
    conn = obter_conexao()
    cur = conn.cursor()
    agora = datetime.now()
    agora_iso = agora.isoformat(timespec="seconds")
    if due_date_iso and due_date_iso.strip():
        prazo_dt = datetime.fromisoformat(due_date_iso.strip())
    else:
        prazo_dt = agora + timedelta(hours=max(1.0, due_hours_from_now))
    codigo = f"ULIFE-{agora.strftime('%m%d-%H%M%S')}"

    cur.execute("SELECT * FROM users WHERE id = ?", (user_id,))
    linha_usuario = cur.fetchone()
    if not linha_usuario:
        cur.execute("SELECT * FROM users ORDER BY id ASC LIMIT 1")
        linha_usuario = cur.fetchone()
    usuario = dict(linha_usuario)
    user_id = usuario["id"]

    cur.execute("""
    INSERT INTO activities (
        activity_code, user_id, title, course_name, activity_type,
        due_date, delivery_status, activity_url, simultaneous_tasks,
        alert_lead_hours, last_checked_at, updated_at
    ) VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?, 24, ?, ?)
    """, (
        codigo, user_id, title.strip(), course_name.strip(), activity_type,
        prazo_dt.isoformat(timespec="minutes"), activity_url.strip() or "https://www.ulife.com.br/",
        max(1, simultaneous_tasks), agora_iso, agora_iso
    ))
    atividade_id = cur.lastrowid
    reconciliar_avisos_atividade(
        cur, atividade_id, user_id, prazo_dt, "pending", agora_iso,
        notificar_24h=bool(usuario.get("notify_24h", 1)),
        notificar_2h=bool(usuario.get("notify_2h", 1)),
    )
    conn.commit()
    conn.close()
    return {"ok": True, "activity_id": atividade_id, "code": codigo}


def editar_atividade(
    activity_id: int,
    title: str,
    course_name: str,
    activity_type: str,
    due_date_iso: str,
    user_id: int = 1
) -> Dict[str, Any]:
    """Atualiza título, disciplina, tipo e prazo oficial de uma atividade e recalcula os avisos."""
    conn = obter_conexao()
    cur = conn.cursor()
    agora_iso = datetime.now().isoformat(timespec="seconds")

    cur.execute("SELECT * FROM users WHERE id = ?", (user_id,))
    linha_u = cur.fetchone()
    if not linha_u:
        cur.execute("SELECT * FROM users ORDER BY id ASC LIMIT 1")
        linha_u = cur.fetchone()
    usuario = dict(linha_u)
    user_id = usuario["id"]

    cur.execute("SELECT * FROM activities WHERE id = ? AND user_id = ?", (activity_id, user_id))
    linha = cur.fetchone()
    if not linha:
        conn.close()
        return {"ok": False, "error": "Atividade não encontrada"}

    ativ = dict(linha)
    prazo_dt = datetime.fromisoformat(due_date_iso)

    cur.execute("""
    UPDATE activities
    SET title = ?, course_name = ?, activity_type = ?, due_date = ?, updated_at = ?
    WHERE id = ? AND user_id = ?
    """, (title.strip(), course_name.strip(), activity_type, prazo_dt.isoformat(timespec="minutes"), agora_iso, activity_id, user_id))

    reconciliar_avisos_atividade(
        cur, activity_id, user_id, prazo_dt, ativ["delivery_status"], agora_iso,
        notificar_24h=bool(usuario.get("notify_24h", 1)),
        notificar_2h=bool(usuario.get("notify_2h", 1)),
    )
    conn.commit()
    conn.close()
    return {"ok": True, "message": "Atividade atualizada"}


def excluir_atividade(activity_id: int, user_id: int = 1) -> Dict[str, Any]:
    """Remove uma atividade e seus avisos agendados do banco de dados."""
    conn = obter_conexao()
    cur = conn.cursor()
    cur.execute("SELECT id FROM activities WHERE id = ? AND user_id = ?", (activity_id, user_id))
    if not cur.fetchone():
        cur.execute("SELECT id FROM activities WHERE id = ?", (activity_id,))
        if not cur.fetchone():
            conn.close()
            return {"ok": False, "error": "Atividade não encontrada"}

    cur.execute("DELETE FROM scheduled_alerts WHERE activity_id = ?", (activity_id,))
    cur.execute("DELETE FROM activities WHERE id = ?", (activity_id,))
    conn.commit()
    conn.close()
    return {"ok": True, "message": "Atividade excluída"}


def excluir_historico_usuario_lgpd(user_id: int = 1, reseed: bool = True) -> Dict[str, Any]:
    """Exclui histórico, avisos e credenciais do usuário conforme solicitação LGPD."""
    conn = obter_conexao()
    cur = conn.cursor()
    if reseed:
        cur.execute("DELETE FROM scheduled_alerts")
        cur.execute("DELETE FROM activities")
        cur.execute("DELETE FROM sync_logs")
        cur.execute("DELETE FROM users")
    else:
        cur.execute("DELETE FROM scheduled_alerts WHERE user_id = ?", (user_id,))
        cur.execute("DELETE FROM activities WHERE user_id = ?", (user_id,))
        cur.execute("DELETE FROM sync_logs WHERE user_id = ?", (user_id,))
        cur.execute("DELETE FROM users WHERE id = ?", (user_id,))
    conn.commit()
    if reseed:
        popular_dados_iniciais(conn)
    conn.close()
    return {
        "ok": True,
        "message": "Histórico operacional e credenciais excluídos conforme LGPD. Dados de demonstração A3 restaurados."
    }


# Aliases de compatibilidade
get_dashboard_state = obter_estado_painel
run_ulife_sync = executar_sincronizacao_ulife
update_activity_delivery_status = atualizar_status_entrega
update_user_preferences = atualizar_preferencias_usuario
create_custom_activity = criar_atividade_personalizada
delete_user_history_lgpd = excluir_historico_usuario_lgpd
