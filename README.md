# Prazos Ulife 2.0 — Plataforma Multiplataforma (PC Windows, Android Mobile e Serviço em Nuvem)

Implementação funcional da evolução proposta no documento **Prazos Ulife — Proposta de transformação digital (Projeto A3)**.

## O que foi construído

1. **Serviço em Nuvem & API Multiplataforma (`backend/server.py`, `backend/ulife_sync.py`, `backend/database.py`)**:
   - Consulta periódica automatizada ao Ulife (ciclo de **5 minutos** no worker em nuvem e **15 minutos** no app desktop, além de consulta na abertura e manual).
   - **Filtro de 7 dias (Objetivo A3)**: destaca apenas atividades e provas pendentes com vencimento nos próximos 7 dias.
   - **Lista Auxiliar `Ulife · Avisos`**: cria automaticamente os **2 lembretes auxiliares (24 horas e 2 horas antes)** e realiza a **limpeza/cancelamento automático** assim que a entrega é confirmada ou o prazo vence.
   - **Simulador de Fluxos TO-BE (Página 3)**: permite testar e demonstrar para a banca:
     - Consulta normal com sucesso
     - Falha de autenticação institucional / MFA exigido (`auth_failure`)
     - Indisponibilidade do portal Ulife (`portal_unavailable`)
     - Estado de entrega desconhecido após mudança de layout (`unknown_delivery_state`)
   - **Conformidade e LGPD (Página 4)**: separação por usuário, histórico operacional (`sync_logs`) e botão de exclusão de histórico a pedido do usuário.

2. **Aplicativo Android Mobile & PWA (`mobile_web/index.html`, `manifest.json`, `sw.js`)**:
   - Interface mobile instalável no Android (PWA com Service Worker e Web Notifications) acessível diretamente no celular via Wi-Fi (`http://<IP-DO-PC>:8055`) ou navegador local (`http://127.0.0.1:8055`).
   - Inclui **Simulador de Widget Nativo do Android**, confirmação de entrega com 1 toque, link direto para a atividade no Ulife e exportação de lembretes `.ics` com alarmes de 24h e 2h para Google Calendar / Apple Lembretes.

3. **Aplicativo Desktop Nativo para Windows (`pc_desktop/windows_app.py`)**:
   - Evolução para Windows do protótipo macOS (*Prazos Ulife 1.1.1*).
   - Possui modo completo e **Modo Painel Compacto (estilo Barra/Bandeja)** sempre visível, sincronização automática em segundo plano e alertas nativos no Windows.

4. **Aplicação Conceitual de Machine Learning & Indicadores do Piloto (`backend/ml_analytics.py`)**:
   - Árvore de decisão treinada (75% treino / 25% teste) comparada contra previsão simples de referência, sem vazamento de atributos pós-entrega.
   - Gera automaticamente o arquivo **`data/orange_prazos_ulife_simulacao_a3.csv`** pronto para abrir no **Orange Data Mining** durante a apresentação da banca.

---

## Como executar

### Opção 1: Iniciar Tudo (Servidor + App Windows + App Android Mobile)
Dê dois cliques em [`iniciar_prazos_ulife.bat`](iniciar_prazos_ulife.bat) ou execute no terminal:
```powershell
python c:\Users\João\Desktop\reset\prazos_ulife\pc_desktop\windows_app.py
```

### Opção 2: Rodar apenas o Serviço em Nuvem / App Android Mobile
```powershell
cd c:\Users\João\Desktop\reset\prazos_ulife
python -m uvicorn backend.server:app --host 0.0.0.0 --port 8055
```
Depois abra:
- **No PC:** `http://127.0.0.1:8055`
- **No Celular Android (conectado no mesmo Wi-Fi):** o endereço `http://192.168.x.x:8055` exibido no topo do painel.
