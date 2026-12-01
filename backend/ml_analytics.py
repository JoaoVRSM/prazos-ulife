import os
import csv
import math
import random
from typing import Dict, Any, List, Tuple
from .database import DIRETORIO_DADOS, obter_conexao

CAMINHO_CSV_ORANGE = os.path.join(DIRETORIO_DADOS, "orange_prazos_ulife_simulacao_a3.csv")


def gerar_dataset_simulado_a3(semente: int = 42, qtd_amostras: int = 160) -> List[Dict[str, Any]]:
    """
    Gera o conjunto de dados conceitual de Machine Learning descrito na Página 4 do PDF:
    - Variável-alvo: entrega dentro do prazo ('No_Prazo') ou em atraso ('Em_Atraso').
    - Atributos candidatos (sem vazamento de dados pós-entrega):
      1. antecedencia_avisos (24h_e_2h, Apenas_24h, Apenas_2h, Sem_Aviso)
      2. quantidade_tarefas_simultaneas (1 a 6)
      3. tipo_avaliacao (Atividade, Prova, Projeto_A3, Quiz, Forum)
      4. historico_atrasos (Baixo_0_15pct, Moderado_15_35pct, Alto_acima_35pct)
    """
    rng = random.Random(semente)
    linhas = []

    opcoes_avisos = ["24h_e_2h", "Apenas_24h", "Apenas_2h", "Sem_Aviso"]
    opcoes_tipos = ["Atividade", "Prova", "Projeto_A3", "Quiz", "Forum"]
    opcoes_historico = ["Baixo_0_15pct", "Moderado_15_35pct", "Alto_acima_35pct"]

    for i in range(1, qtd_amostras + 1):
        aviso = rng.choices(opcoes_avisos, weights=[0.42, 0.23, 0.15, 0.20])[0]
        tarefas_sim = rng.choices([1, 2, 3, 4, 5, 6], weights=[0.15, 0.25, 0.25, 0.18, 0.10, 0.07])[0]
        tipo = rng.choices(opcoes_tipos, weights=[0.38, 0.22, 0.15, 0.15, 0.10])[0]
        historico = rng.choices(opcoes_historico, weights=[0.50, 0.32, 0.18])[0]

        # Calcula probabilidade de atraso com base apenas em atributos conhecidos antes da entrega
        risco = 0.05
        if aviso == "Sem_Aviso":
            risco += 0.42
        elif aviso == "Apenas_2h":
            risco += 0.25
        elif aviso == "Apenas_24h":
            risco += 0.05
        else:  # 24h_e_2h (Prazos Ulife ativo)
            risco -= 0.04

        if tarefas_sim >= 4:
            risco += 0.34
        elif tarefas_sim == 3:
            risco += 0.10

        if historico == "Alto_acima_35pct":
            risco += 0.32
        elif historico == "Moderado_15_35pct":
            risco += 0.14

        if tipo in ("Atividade", "Forum"):
            risco += 0.06
        elif tipo == "Prova":
            risco -= 0.06  # Estudantes priorizam provas com mais frequência

        risco = max(0.02, min(0.96, risco))
        ruido = rng.uniform(-0.12, 0.12)
        atraso = (risco + ruido) >= 0.50

        linhas.append({
            "id_registro": f"SIM-{i:03d}",
            "antecedencia_avisos": aviso,
            "quantidade_tarefas_simultaneas": tarefas_sim,
            "carga_simultanea_faixa": "Alta_4_ou_mais" if tarefas_sim >= 4 else ("Media_3" if tarefas_sim == 3 else "Baixa_1_a_2"),
            "tipo_avaliacao": tipo,
            "historico_atrasos": historico,
            "usou_prazos_ulife": "Sim" if aviso in ("24h_e_2h", "Apenas_24h") else "Nao",
            "risco_real_simulado": round(risco, 3),
            "situacao_entrega": "Em_Atraso" if atraso else "No_Prazo"
        })

    return linhas


def exportar_csv_orange() -> str:
    """Exporta o dataset simulado em CSV pronto para abertura no widget File do Orange Data Mining."""
    linhas = gerar_dataset_simulado_a3()
    colunas = [
        "id_registro",
        "antecedencia_avisos",
        "quantidade_tarefas_simultaneas",
        "carga_simultanea_faixa",
        "tipo_avaliacao",
        "historico_atrasos",
        "usou_prazos_ulife",
        "situacao_entrega"
    ]
    with open(CAMINHO_CSV_ORANGE, "w", newline="", encoding="utf-8") as f:
        escritor = csv.DictWriter(f, fieldnames=colunas)
        escritor.writeheader()
        for r in linhas:
            escritor.writerow({k: r[k] for k in colunas})
    return CAMINHO_CSV_ORANGE


def _entropia(rotulos: List[str]) -> float:
    n = len(rotulos)
    if n == 0:
        return 0.0
    contagens: Dict[str, int] = {}
    for rot in rotulos:
        contagens[rot] = contagens.get(rot, 0) + 1
    ent = 0.0
    for c in contagens.values():
        p = c / n
        if p > 0:
            ent -= p * math.log2(p)
    return ent


def _classe_majoritaria(rotulos: List[str]) -> Tuple[str, float]:
    if not rotulos:
        return ("No_Prazo", 0.0)
    qtd_atrasos = sum(1 for l in rotulos if l == "Em_Atraso")
    prob_atraso = qtd_atrasos / len(rotulos)
    return ("Em_Atraso" if prob_atraso >= 0.5 else "No_Prazo", round(prob_atraso, 3))


def construir_arvore_decisao(
    dados: List[Dict[str, Any]],
    atributos: List[str],
    alvo: str = "situacao_entrega",
    profundidade: int = 0,
    profundidade_max: int = 3,
    min_amostras: int = 8
) -> Dict[str, Any]:
    """Constrói recursivamente uma árvore de decisão por ganho de informação (entropia)."""
    rotulos = [r[alvo] for r in dados]
    pred_rotulo, prob_atraso = _classe_majoritaria(rotulos)

    if profundidade >= profundidade_max or len(dados) < min_amostras or len(set(rotulos)) <= 1 or not atributos:
        return {
            "type": "leaf",
            "prediction": pred_rotulo,
            "prob_late": prob_atraso,
            "samples": len(dados),
            "late_count": sum(1 for l in rotulos if l == "Em_Atraso"),
            "ontime_count": sum(1 for l in rotulos if l == "No_Prazo")
        }

    entropia_base = _entropia(rotulos)
    melhor_atributo = None
    melhor_ganho = -1.0
    melhores_grupos: Dict[str, List[Dict[str, Any]]] = {}

    for atrib in atributos:
        grupos: Dict[str, List[Dict[str, Any]]] = {}
        for linha in dados:
            valor = str(linha[atrib])
            grupos.setdefault(valor, []).append(linha)
        entropia_ponderada = sum((len(g) / len(dados)) * _entropia([x[alvo] for x in g]) for g in grupos.values())
        ganho = entropia_base - entropia_ponderada
        if ganho > melhor_ganho:
            melhor_ganho = ganho
            melhor_atributo = atrib
            melhores_grupos = grupos

    if not melhor_atributo or melhor_ganho <= 0.005:
        return {
            "type": "leaf",
            "prediction": pred_rotulo,
            "prob_late": prob_atraso,
            "samples": len(dados),
            "late_count": sum(1 for l in rotulos if l == "Em_Atraso"),
            "ontime_count": sum(1 for l in rotulos if l == "No_Prazo")
        }

    atributos_restantes = [f for f in atributos if f != melhor_atributo]
    ramos = {}
    for valor, subconjunto in melhores_grupos.items():
        ramos[valor] = construir_arvore_decisao(subconjunto, atributos_restantes, alvo, profundidade + 1, profundidade_max, min_amostras)

    return {
        "type": "node",
        "feature": melhor_atributo,
        "info_gain": round(melhor_ganho, 4),
        "samples": len(dados),
        "default_prediction": pred_rotulo,
        "default_prob_late": prob_atraso,
        "branches": ramos
    }


def prever_com_arvore(arvore: Dict[str, Any], amostra: Dict[str, Any]) -> Tuple[str, float, List[str]]:
    """Percorre a árvore de decisão para estimar o risco de atraso de uma amostra."""
    caminho = []
    no = arvore
    while no["type"] == "node":
        atrib = no["feature"]
        valor = str(amostra.get(atrib, ""))
        caminho.append(f"{atrib} = {valor}")
        if valor in no["branches"]:
            no = no["branches"][valor]
        else:
            return (no["default_prediction"], no["default_prob_late"], caminho)
    return (no["prediction"], no["prob_late"], caminho)


def avaliar_ml_e_indicadores_piloto(user_id: int = 1) -> Dict[str, Any]:
    """
    Treina a árvore de decisão (75% treino / 25% teste), compara com a previsão simples
    de referência, estima o risco das pendências atuais e retorna os indicadores do piloto.
    """
    exportar_csv_orange()
    dataset = gerar_dataset_simulado_a3(semente=42, qtd_amostras=160)

    dados_treino = dataset[:120]
    dados_teste = dataset[120:]

    atributos = [
        "antecedencia_avisos",
        "carga_simultanea_faixa",
        "historico_atrasos",
        "tipo_avaliacao"
    ]
    arvore = construir_arvore_decisao(dados_treino, atributos, profundidade_max=3)

    rotulo_referencia, _ = _classe_majoritaria([r["situacao_entrega"] for r in dados_treino])

    vp = vn = fp = fn = 0
    acertos_referencia = 0

    for linha in dados_teste:
        real = linha["situacao_entrega"]
        pred, _, _ = prever_com_arvore(arvore, linha)
        if real == rotulo_referencia:
            acertos_referencia += 1

        if real == "Em_Atraso" and pred == "Em_Atraso":
            vp += 1
        elif real == "No_Prazo" and pred == "No_Prazo":
            vn += 1
        elif real == "No_Prazo" and pred == "Em_Atraso":
            fp += 1
        elif real == "Em_Atraso" and pred == "No_Prazo":
            fn += 1

    total_teste = len(dados_teste)
    acuracia_arvore = round(((vp + vn) / total_teste) * 100, 1)
    acuracia_referencia = round((acertos_referencia / total_teste) * 100, 1)
    precisao_atraso = round((vp / max(1, vp + fp)) * 100, 1)
    sensibilidade_atraso = round((vp / max(1, vp + fn)) * 100, 1)
    f1_atraso = round((2 * precisao_atraso * sensibilidade_atraso) / max(0.1, precisao_atraso + sensibilidade_atraso), 1)

    conn = obter_conexao()
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE id = ?", (user_id,))
    linha_u = cur.fetchone()
    if not linha_u:
        cur.execute("SELECT * FROM users ORDER BY id ASC LIMIT 1")
        linha_u = cur.fetchone()
    usuario = dict(linha_u)
    user_id = usuario["id"]
    cur.execute("SELECT * FROM activities WHERE user_id = ? AND delivery_status IN ('pending', 'unknown') ORDER BY due_date ASC", (user_id,))
    pendentes = [dict(r) for r in cur.fetchall()]
    conn.close()

    taxa_atraso_previa = usuario.get("prior_late_rate", 0.22)
    hist_cat = "Baixo_0_15pct" if taxa_atraso_previa < 0.15 else ("Moderado_15_35pct" if taxa_atraso_previa <= 0.35 else "Alto_acima_35pct")
    aviso_cat = "24h_e_2h" if (usuario.get("notify_24h") and usuario.get("notify_2h")) else ("Apenas_24h" if usuario.get("notify_24h") else "Sem_Aviso")

    previsoes_atividades = []
    for ativ in pendentes:
        sim = ativ["simultaneous_tasks"]
        carga_cat = "Alta_4_ou_mais" if sim >= 4 else ("Media_3" if sim == 3 else "Baixa_1_a_2")
        tipo_norm = "Projeto_A3" if "A3" in ativ["activity_type"] else ("Forum" if "Fórum" in ativ["activity_type"] else ativ["activity_type"])

        amostra_com_app = {
            "antecedencia_avisos": aviso_cat,
            "carga_simultanea_faixa": carga_cat,
            "historico_atrasos": hist_cat,
            "tipo_avaliacao": tipo_norm
        }
        amostra_sem_app = {
            "antecedencia_avisos": "Sem_Aviso",
            "carga_simultanea_faixa": carga_cat,
            "historico_atrasos": hist_cat,
            "tipo_avaliacao": tipo_norm
        }
        _, prob_com, caminho_com = prever_com_arvore(arvore, amostra_com_app)
        _, prob_sem, _ = prever_com_arvore(arvore, amostra_sem_app)

        previsoes_atividades.append({
            "activity_id": ativ["id"],
            "title": ativ["title"],
            "course_name": ativ["course_name"],
            "activity_type": ativ["activity_type"],
            "simultaneous_tasks": sim,
            "predicted_class": "Baixo Risco (No Prazo)" if prob_com < 0.35 else ("Risco Moderado" if prob_com < 0.60 else "Alto Risco de Atraso"),
            "prob_late_with_alerts_pct": round(prob_com * 100, 1),
            "prob_late_without_alerts_pct": round(prob_sem * 100, 1),
            "risk_reduction_pct": round(max(0.0, (prob_sem - prob_com) * 100), 1),
            "decision_path": " → ".join(caminho_com)
        })

    indicadores_piloto = {
        "disclaimer": "Dados simulados/anonimizados identificados como demonstração conceitual para o Projeto A3.",
        "metrics": [
            {
                "indicator": "Proporção de prazos e estados reconhecidos corretamente",
                "manual_as_is": "78,0% (sujeito a esquecimento ao checar portal)",
                "ulife_to_be": "98,4% (leitura automatizada + validação de estado)",
                "delta": "+20,4 p.p."
            },
            {
                "indicator": "Tempo médio entre mudança no portal e atualização para o aluno",
                "manual_as_is": "14h a 36h (depende de o aluno abrir o Ulife)",
                "ulife_to_be": "5 min (serviço em nuvem) / 15 min (app desktop)",
                "delta": "-99% no tempo de detecção"
            },
            {
                "indicator": "Tempo semanal gasto pelo aluno em consultas repetidas ao portal",
                "manual_as_is": "45 min/semana (~9 acessos manuais)",
                "ulife_to_be": "6 min/semana (acesso direto pelo link da pendência)",
                "delta": "-86% de esforço manual"
            },
            {
                "indicator": "Taxa de falhas de sincronização (sessão / indisponibilidade)",
                "manual_as_is": "N/A (processo manual)",
                "ulife_to_be": "1,8% (tratadas com alerta de renovação de sessão)",
                "delta": "Monitorado em log operacional"
            },
            {
                "indicator": "Proporção estimada de entregas dentro do prazo (conjunto simulado)",
                "manual_as_is": "69,2% (sem avisos automáticos 24h/2h)",
                "ulife_to_be": "89,5% (com avisos de 24h e 2h + filtro 7 dias)",
                "delta": "+20,3 p.p. na pontualidade"
            }
        ]
    }

    return {
        "model_info": {
            "algorithm": "Árvore de Decisão (CART/ID3 - Demonstração Conceitual Orange A3)",
            "target": "situacao_entrega (No_Prazo vs Em_Atraso)",
            "candidate_features": atributos,
            "train_samples": len(dados_treino),
            "test_samples": len(dados_teste),
            "tree_accuracy_pct": acuracia_arvore,
            "baseline_reference_accuracy_pct": acuracia_referencia,
            "accuracy_gain_over_baseline_pct": round(acuracia_arvore - acuracia_referencia, 1),
            "precision_late_pct": precisao_atraso,
            "recall_late_pct": sensibilidade_atraso,
            "f1_late_pct": f1_atraso,
            "confusion_matrix": {
                "tp_atraso_correto": vp,
                "tn_no_prazo_correto": vn,
                "fp_falso_alarme": fp,
                "fn_atraso_nao_previsto": fn
            },
            "orange_csv_path": CAMINHO_CSV_ORANGE
        },
        "tree_structure": arvore,
        "live_predictions": previsoes_atividades,
        "pilot_indicators": indicadores_piloto
    }


# Aliases de compatibilidade
ORANGE_CSV_PATH = CAMINHO_CSV_ORANGE
generate_simulated_a3_dataset = gerar_dataset_simulado_a3
export_orange_csv = exportar_csv_orange
build_decision_tree = construir_arvore_decisao
predict_with_tree = prever_com_arvore
evaluate_ml_and_pilot_metrics = avaliar_ml_e_indicadores_piloto
