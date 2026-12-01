import os
import socket
import asyncio
from datetime import datetime, timezone
from contextlib import asynccontextmanager
from pydantic import BaseModel
from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse
from fastapi.middleware.cors import CORSMiddleware

from .database import inicializar_banco, obter_conexao
from .ulife_sync import (
    obter_estado_painel,
    executar_sincronizacao_ulife,
    atualizar_status_entrega,
    atualizar_preferencias_usuario,
    criar_atividade_personalizada,
    editar_atividade,
    excluir_atividade,
    excluir_historico_usuario_lgpd,
)
from .ml_analytics import (
    avaliar_ml_e_indicadores_piloto,
    exportar_csv_orange,
    prever_com_arvore,
    construir_arvore_decisao,
    gerar_dataset_simulado_a3,
)

DIRETORIO_BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIRETORIO_WEB_MOBILE = os.path.join(DIRETORIO_BASE, "mobile_web")


def obter_ip_local() -> str:
    """Descobre o endereço IP na rede Wi-Fi local para acesso pelo aplicativo Android."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


async def trabalhador_nuvem_periodico():
    """Loop em segundo plano do serviço em nuvem para consultar o Ulife periodicamente."""
    while True:
        try:
            conn = obter_conexao()
            cur = conn.cursor()
            cur.execute("SELECT sync_interval_min FROM users WHERE id = 1")
            linha = cur.fetchone()
            conn.close()
            intervalo_seg = max(60, int(linha["sync_interval_min"] if linha else 5) * 60)
        except Exception:
            intervalo_seg = 300

        await asyncio.sleep(intervalo_seg)
        try:
            executar_sincronizacao_ulife(user_id=1, trigger_source="nuvem_periodico", simulate_mode="normal")
        except Exception:
            pass


@asynccontextmanager
async def ciclo_de_vida(app: FastAPI):
    inicializar_banco()
    exportar_csv_orange()
    tarefa = asyncio.create_task(trabalhador_nuvem_periodico())
    yield
    tarefa.cancel()


app = FastAPI(
    title="Prazos Ulife · Serviço em Nuvem & API Multiplataforma",
    description="API em português para acompanhamento acadêmico em Windows, Android, macOS e iPhone.",
    version="2.2.0-A3",
    lifespan=ciclo_de_vida
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class RequisicaoAtualizarStatus(BaseModel):
    delivery_status: str


class RequisicaoNovaAtividade(BaseModel):
    title: str
    course_name: str
    activity_type: str = "Atividade"
    due_hours_from_now: float = 48.0
    due_date: str = ""
    activity_url: str = "https://www.ulife.com.br/student/activity/nova"
    simultaneous_tasks: int = 3


class RequisicaoEditarAtividade(BaseModel):
    title: str
    course_name: str
    activity_type: str = "Atividade"
    due_date: str


class RequisicaoSincronizacao(BaseModel):
    trigger_source: str = "manual"
    simulate_mode: str = "normal"


class RequisicaoPreferencias(BaseModel):
    sync_interval_min: int = 5
    notify_24h: bool = True
    notify_2h: bool = True
    retention_days: int = 90
    ra_login: str = ""


class RequisicaoSimulacaoML(BaseModel):
    antecedencia_avisos: str = "24h_e_2h"
    tarefas_simultaneas: int = 4
    tipo_avaliacao: str = "Atividade"
    historico_atrasos: str = "Moderado_15_35pct"


class RequisicaoLoginFicticio(BaseModel):
    ra: str
    senha: str
    nome: str = ""


def _anexar_rede_local(estado: dict) -> dict:
    ip_local = obter_ip_local()
    estado["lan_ip"] = ip_local
    estado["mobile_url"] = f"http://{ip_local}:8055"
    return estado


@app.post("/api/login", summary="Login fictício institucional com RA e senha")
def api_login_ficticio(req: RequisicaoLoginFicticio):
    ra_limpo = req.ra.strip()
    if len(ra_limpo) < 4 or len(req.senha.strip()) < 3:
        return {"ok": False, "message": "Informe um RA válido (mín. 4 caracteres) e senha (mín. 3 caracteres)."}

    email_inst = ra_limpo if "@" in ra_limpo else f"{ra_limpo}@ulife.com.br"
    nome_aluno = req.nome.strip() or f"Aluno RA {ra_limpo.split('@')[0]}"

    conn = obter_conexao()
    cur = conn.cursor()
    cur.execute("SELECT id FROM users ORDER BY id ASC LIMIT 1")
    linha = cur.fetchone()
    if linha:
        cur.execute(
            "UPDATE users SET ra_login = ?, name = ?, session_state = 'valid' WHERE id = ?",
            (email_inst, nome_aluno, linha["id"])
        )
        conn.commit()
    conn.close()

    estado = _anexar_rede_local(obter_estado_painel(user_id=1))
    return {"ok": True, "message": f"Conectado como {email_inst}", "state": estado}


@app.get("/api/state", summary="Obtém o estado atual do aluno, pendências e avisos")
def api_obter_estado(user_id: int = 1):
    return _anexar_rede_local(obter_estado_painel(user_id=user_id))


@app.post("/api/sync", summary="Executa consulta ao portal Ulife ou simula exceção TO-BE")
def api_executar_sincronizacao(req: RequisicaoSincronizacao):
    resultado = executar_sincronizacao_ulife(
        user_id=1,
        trigger_source=req.trigger_source,
        simulate_mode=req.simulate_mode
    )
    estado = _anexar_rede_local(obter_estado_painel(user_id=1))
    return {"sync_result": resultado, "state": estado}


@app.post("/api/settings", summary="Salva preferências de intervalo, avisos 24h/2h e LGPD")
def api_salvar_preferencias(req: RequisicaoPreferencias):
    resultado = atualizar_preferencias_usuario(
        sync_interval_min=req.sync_interval_min,
        notify_24h=req.notify_24h,
        notify_2h=req.notify_2h,
        retention_days=req.retention_days,
        ra_login=req.ra_login,
        user_id=1
    )
    estado = _anexar_rede_local(obter_estado_painel(user_id=1))
    return {"result": resultado, "state": estado}


@app.post("/api/activities/{activity_id}/status", summary="Atualiza estado de entrega e limpa avisos futuros")
def api_atualizar_status_atividade(activity_id: int, req: RequisicaoAtualizarStatus):
    resultado = atualizar_status_entrega(activity_id, req.delivery_status, user_id=1)
    estado = _anexar_rede_local(obter_estado_painel(user_id=1))
    return {"result": resultado, "state": estado}


@app.post("/api/activities", summary="Cadastra nova atividade de teste e agenda avisos")
def api_criar_atividade(req: RequisicaoNovaAtividade):
    resultado = criar_atividade_personalizada(
        title=req.title,
        course_name=req.course_name,
        activity_type=req.activity_type,
        due_hours_from_now=req.due_hours_from_now,
        due_date_iso=req.due_date,
        activity_url=req.activity_url,
        simultaneous_tasks=req.simultaneous_tasks,
        user_id=1
    )
    estado = _anexar_rede_local(obter_estado_painel(user_id=1))
    return {"result": resultado, "state": estado}


@app.put("/api/activities/{activity_id}", summary="Edita dados e prazo de uma atividade")
def api_editar_atividade(activity_id: int, req: RequisicaoEditarAtividade):
    resultado = editar_atividade(
        activity_id=activity_id,
        title=req.title,
        course_name=req.course_name,
        activity_type=req.activity_type,
        due_date_iso=req.due_date,
        user_id=1
    )
    estado = _anexar_rede_local(obter_estado_painel(user_id=1))
    return {"result": resultado, "state": estado}


@app.delete("/api/activities/{activity_id}", summary="Exclui uma atividade e seus avisos")
def api_excluir_atividade(activity_id: int):
    resultado = excluir_atividade(activity_id=activity_id, user_id=1)
    estado = _anexar_rede_local(obter_estado_painel(user_id=1))
    return {"result": resultado, "state": estado}


@app.get("/api/ml", summary="Retorna métricas da árvore de decisão e indicadores do piloto")
def api_obter_ml():
    return avaliar_ml_e_indicadores_piloto(user_id=1)


@app.post("/api/ml/what-if", summary="Simula risco de atraso na árvore de decisão")
def api_simular_risco_ml(req: RequisicaoSimulacaoML):
    dataset = gerar_dataset_simulado_a3(semente=42, qtd_amostras=160)
    dados_treino = dataset[:120]
    atributos = ["antecedencia_avisos", "carga_simultanea_faixa", "historico_atrasos", "tipo_avaliacao"]
    arvore = construir_arvore_decisao(dados_treino, atributos, profundidade_max=3)

    carga = "Alta_4_ou_mais" if req.tarefas_simultaneas >= 4 else ("Media_3" if req.tarefas_simultaneas == 3 else "Baixa_1_a_2")
    amostra = {
        "antecedencia_avisos": req.antecedencia_avisos,
        "carga_simultanea_faixa": carga,
        "historico_atrasos": req.historico_atrasos,
        "tipo_avaliacao": req.tipo_avaliacao
    }
    pred, prob_atraso, caminho = prever_com_arvore(arvore, amostra)
    return {
        "predicted_label": pred,
        "prob_late_pct": round(prob_atraso * 100, 1),
        "risk_tier": "Baixo Risco" if prob_atraso < 0.35 else ("Risco Moderado" if prob_atraso < 0.60 else "Alto Risco de Atraso"),
        "decision_path": caminho
    }


@app.get("/api/ml/orange-csv", summary="Baixa o arquivo CSV pronto para o Orange Data Mining")
def api_baixar_csv_orange():
    caminho_csv = exportar_csv_orange()
    return FileResponse(
        caminho_csv,
        media_type="text/csv",
        filename="orange_prazos_ulife_simulacao_a3.csv"
    )


@app.post("/api/lgpd/reset", summary="Exclui histórico do usuário (LGPD) e restaura piloto")
def api_excluir_dados_lgpd():
    resultado = excluir_historico_usuario_lgpd(user_id=1, reseed=True)
    estado = _anexar_rede_local(obter_estado_painel(user_id=1))
    return {"result": resultado, "state": estado}


@app.get("/api/reminders.ics", summary="Exporta calendário iCalendar (.ics) com alarmes de 24h e 2h")
def api_exportar_lembretes_ics():
    estado = obter_estado_painel(user_id=1)
    dtstamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    linhas = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "PRODID:-//Prazos Ulife//Projeto A3 Multiplataforma//PT-BR",
        "X-WR-CALNAME:Ulife · Prazos e Avisos (7 Dias)",
    ]
    for ativ in estado.get("pending_7days", []):
        dt = datetime.fromisoformat(ativ["due_date"])
        dt_str = dt.strftime("%Y%m%dT%H%M00")
        linhas.extend([
            "BEGIN:VEVENT",
            f"UID:{ativ['activity_code']}@prazos.ulife.a3",
            f"DTSTAMP:{dtstamp}",
            f"DTSTART:{dt_str}",
            f"DTEND:{dt_str}",
            "STATUS:CONFIRMED",
            f"SUMMARY:[Ulife] {ativ['title']}",
            f"DESCRIPTION:Disciplina: {ativ['course_name']}\\nTipo: {ativ['activity_type']}\\nLink oficial: {ativ['activity_url']}",
            f"URL:{ativ['activity_url']}",
            "BEGIN:VALARM",
            "TRIGGER:-PT24H",
            "ACTION:DISPLAY",
            f"DESCRIPTION:Ulife · Avisos (24h antes): {ativ['title']}",
            "END:VALARM",
            "BEGIN:VALARM",
            "TRIGGER:-PT2H",
            "ACTION:DISPLAY",
            f"DESCRIPTION:Ulife · Avisos (2h antes): {ativ['title']}",
            "END:VALARM",
            "END:VEVENT"
        ])
    linhas.append("END:VCALENDAR")
    conteudo_ics = "\r\n".join(linhas)
    return PlainTextResponse(
        content=conteudo_ics,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=prazos_ulife_7dias.ics"}
    )


@app.get("/manifest.json")
def servir_manifesto():
    return FileResponse(os.path.join(DIRETORIO_WEB_MOBILE, "manifest.json"), media_type="application/manifest+json")


@app.get("/sw.js")
def servir_service_worker():
    return FileResponse(os.path.join(DIRETORIO_WEB_MOBILE, "sw.js"), media_type="application/javascript")


@app.get("/", response_class=HTMLResponse)
def servir_aplicativo_web_mobile():
    caminho_index = os.path.join(DIRETORIO_WEB_MOBILE, "index.html")
    with open(caminho_index, "r", encoding="utf-8") as f:
        return HTMLResponse(
            content=f.read(),
            headers={"Cache-Control": "no-cache, no-store, must-revalidate"}
        )


# Alias de compatibilidade
get_lan_ip = obter_ip_local
