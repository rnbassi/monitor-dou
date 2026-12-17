#!/usr/bin/env python3
"""Decide o que a tarefa de resumo do Claude deve fazer nesta execução.

A tarefa roda de hora em hora nos dias úteis, nos minutos :49, das 12:49 às 19:49 (Brasília).
Cada execução cuida dos arquivos que chegaram ao repositório na "sua" janela de tempo,
de modo que cada dia é resumido uma única vez, pela primeira execução depois de o arquivo chegar.

Uso: python resumo_status.py /caminho/do/clone
Imprime um JSON: {"acao": ..., "data": "AAAA-MM-DD", "motivo": ...}
  acao = "resumir"            → fazer e enviar o resumo do dia
         "aviso_erro_coleta"  → a coleta terminou com erro: avisar o usuário
         "erro_fim_do_dia"    → última execução do dia e o arquivo não chegou: avisar o usuário
         "nada"               → não enviar nada
"""
import json
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

BRT = timezone(timedelta(hours=-3))
MINUTO = 49
PRIMEIRA_HORA, ULTIMA_HORA = 12, 19
FOLGA = timedelta(minutes=3)   # limite da janela: horário da execução + 3 min
ESPERA = timedelta(minutes=5)  # espera até +5 min para pegar commits que ainda estão sendo enviados


def horario_da_execucao(agora):
    slot = agora.replace(minute=MINUTO, second=0, microsecond=0)
    if agora < slot:
        slot -= timedelta(hours=1)
    return slot


def decidir(repo, agora, esperar=True):
    repo = Path(repo)
    dia = agora.date()
    data = dia.isoformat()
    if dia.weekday() >= 5:
        return {"acao": "nada", "data": data, "motivo": "fim de semana"}

    slot = horario_da_execucao(agora)
    if slot.hour < PRIMEIRA_HORA:
        return {"acao": "nada", "data": data, "motivo": "antes do horário do resumo"}
    ultima = slot.hour >= ULTIMA_HORA

    if esperar and agora < slot + ESPERA:
        time.sleep((slot + ESPERA - agora).total_seconds())
    if esperar:
        subprocess.run(["git", "-C", str(repo), "pull", "-q", "--depth", "50"], check=False)

    marca = repo / "resultados" / f"{data}.enviado"
    arq = repo / "resultados" / f"{data}.json"
    if not marca.exists() or not arq.exists():
        if ultima:
            pend = repo / "resultados" / f"{data}.pendente"
            motivo = pend.read_text(encoding="utf-8").strip() if pend.exists() else \
                "a coleta do GitHub não rodou ou ainda não terminou (atraso do agendamento do GitHub)"
            return {"acao": "erro_fim_do_dia", "data": data, "motivo": motivo}
        return {"acao": "nada", "data": data, "motivo": "arquivo do dia ainda não chegou"}

    saida = subprocess.run(["git", "-C", str(repo), "log", "-1", "--format=%cI", "--",
                            f"resultados/{data}.enviado"], capture_output=True, text=True).stdout.strip()
    chegada = datetime.fromisoformat(saida).astimezone(BRT) if saida else agora
    fim_janela = slot + FOLGA
    inicio_janela = None if slot.hour == PRIMEIRA_HORA else slot - timedelta(hours=1) + FOLGA
    if chegada > fim_janela or (inicio_janela and chegada <= inicio_janela):
        return {"acao": "nada", "data": data,
                "motivo": f"arquivo chegou às {chegada:%H:%M}; fora da janela desta execução (já resumido ou fica para a próxima)"}

    status = json.loads(arq.read_text(encoding="utf-8")).get("status")
    if status == "ok":
        return {"acao": "resumir", "data": data, "motivo": f"arquivo chegou às {chegada:%H:%M}"}
    if status == "erro":
        return {"acao": "aviso_erro_coleta", "data": data, "motivo": "a coleta terminou com erro"}
    return {"acao": "nada", "data": data, "motivo": "não houve edição do DOU hoje"}


if __name__ == "__main__":
    print(json.dumps(decidir(sys.argv[1], datetime.now(BRT)), ensure_ascii=False))
