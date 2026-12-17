#!/usr/bin/env python3
"""Orquestra a coleta diária com tolerância a atrasos do agendamento do GitHub.

A cada execução (várias por dia útil), olha os últimos dias úteis:
  - dia já concluído (arquivo resultados/AAAA-MM-DD.enviado existe) → ignora;
  - coleta OK → envia e-mail (Gmail ou, na falta, aviso do GitHub) e marca como concluído;
  - sem edição → só marca como concluído se for um dia passado ou já for a última tentativa do dia
    (antes disso, a edição de hoje pode simplesmente ainda não ter saído);
  - falha → tenta de novo na próxima execução; só avisa a falha na última tentativa do dia.

Uso: python rodar.py            (automático)
     python rodar.py AAAA-MM-DD (força uma data: coleta e envia mesmo se já enviada)
"""
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent
RES = BASE / "resultados"
BRT = timezone(timedelta(hours=-3))
HORA_ULTIMA_TENTATIVA = 15  # a partir das 15h (Brasília), falhas e "sem edição" de hoje são definitivas
DIAS_PARA_TRAS = 4


def rodar(cmd):
    print("$", " ".join(cmd), flush=True)
    return subprocess.run([sys.executable] + cmd, cwd=BASE).returncode


def enviar(data):
    cod = rodar(["enviar_email.py", data])
    if cod in (0, 1):  # enviado, ou nada a enviar
        return
    # Gmail não configurado ou falhou: usa o aviso do GitHub (issue), que o GitHub manda por e-mail
    pasta = BASE / "aviso" / data
    if rodar(["dou_monitor_aviso.py", data, os.environ.get("GITHUB_REPOSITORY_OWNER", ""), str(pasta)]) != 0:
        return
    titulo = (pasta / "titulo.txt").read_text(encoding="utf-8")
    url = subprocess.run(["gh", "issue", "create", "--title", titulo, "--body-file", str(pasta / "parte1.md")],
                         capture_output=True, text=True).stdout.strip()
    partes = sorted(pasta.glob("parte*.md"), key=lambda p: int(p.stem[5:]))[1:]
    for p in partes:
        subprocess.run(["gh", "issue", "comment", url, "--body-file", str(p)])


def processar(data, forcar, ultima_tentativa):
    marca = RES / f"{data}.enviado"
    if marca.exists() and not forcar:
        return
    eh_hoje = data == datetime.now(BRT).strftime("%Y-%m-%d")
    rodar(["dou_monitor.py", data])
    arq = RES / f"{data}.json"
    if not arq.exists():
        print(f"{data}: sem arquivo de resultado; tenta de novo depois.")
        return
    r = json.loads(arq.read_text(encoding="utf-8"))
    # Em dia útil, a edição de HOJE nunca é dada como inexistente no mesmo dia: pode ser só atraso.
    # (Dias anteriores são definitivos; um feriado é confirmado na coleta do dia seguinte.)
    if r["status"] == "sem_edicao":
        definitivo = forcar or not eh_hoje
    else:
        definitivo = forcar or ultima_tentativa or not eh_hoje
    pendente = RES / f"{data}.pendente"
    if r["status"] == "ok":
        enviar(data)
    elif not definitivo:
        motivo = (r.get("mensagem") or "").strip()
        if r["status"] == "sem_edicao":
            motivo = motivo or "A edição ainda não está disponível no INLABS."
            motivo = "Edição ainda não publicada: " + motivo
        else:
            motivo = "Falha na coleta: " + motivo[:500]
        print(f"{data}: {motivo} Tenta de novo depois.")
        pendente.write_text(motivo + f" (última verificação: {datetime.now(BRT):%d/%m %H:%M})", encoding="utf-8")
        arq.unlink(); (RES / f"{data}.md").unlink(missing_ok=True)
        return
    elif r["status"] == "erro":
        enviar(data)  # avisa a falha
    pendente.unlink(missing_ok=True)
    marca.write_text(datetime.now(BRT).isoformat(timespec="seconds"), encoding="utf-8")


def main():
    agora = datetime.now(BRT)
    ultima = agora.hour >= HORA_ULTIMA_TENTATIVA
    if len(sys.argv) > 1 and sys.argv[1].strip():
        processar(sys.argv[1].strip(), forcar=True, ultima_tentativa=True)
        return
    for n in range(DIAS_PARA_TRAS, -1, -1):
        dia = (agora - timedelta(days=n)).date()
        if dia.weekday() >= 5:  # sábado e domingo: DOU não circula (edições extras são raras)
            continue
        if n == 0 and agora.hour < 6:  # madrugada: edição de hoje ainda não saiu
            continue
        processar(dia.isoformat(), forcar=False, ultima_tentativa=ultima or n > 0)


if __name__ == "__main__":
    main()
