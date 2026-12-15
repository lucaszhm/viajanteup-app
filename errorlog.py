# -*- coding: utf-8 -*-
"""Registro de falhas de fundo.

Regra: uma falha num video NUNCA pode parar a fila dos outros. Quem roda em
lote chama `record()` e segue para o proximo; quem precisa saber o que
aconteceu le logs/erros.log depois.

Separado do upload.log de proposito: aquele e o diario de tudo que acontece,
este e so o que deu errado, para dar para olhar em dez segundos.
"""
import os
import sys
import traceback
from datetime import datetime

# User data (config, tokens, queues, logs) lives in %APPDATA%\ViajanteUp.
from appdata import DATA_DIR as BASE_DIR  # noqa: E402
PATH = os.path.join(BASE_DIR, "logs", "erros.log")

MAX_BYTES = 512 * 1024          # acima disso, rotaciona

# Gancho opcional: funcao(where, msg, context) chamada depois de cada registro.
# A rodada de fundo pode ligar aqui um aviso externo; a
# interface nao liga, porque la o usuario ja esta vendo o erro na tela.
on_record = None


def _rotate():
    try:
        if os.path.exists(PATH) and os.path.getsize(PATH) > MAX_BYTES:
            os.replace(PATH, PATH + ".1")
    except OSError:
        pass


def record(where, exc, context=""):
    """Anota uma falha e devolve a mensagem curta, para mostrar na interface.

    `where` e o que estava sendo feito ("bilibili.upload", "youtube.refresh").
    Nunca levanta: um erro ao registrar erro nao pode derrubar o processo.
    """
    msg = str(exc).strip() or exc.__class__.__name__
    try:
        os.makedirs(os.path.dirname(PATH), exist_ok=True)
        _rotate()
        with open(PATH, "a", encoding="utf-8") as fh:
            fh.write("\n%s  [%s]\n" % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                       where))
            if context:
                fh.write("  contexto: %s\n" % context)
            fh.write("  %s\n" % msg)
            if isinstance(exc, BaseException):
                tb = "".join(traceback.format_exception(
                    type(exc), exc, exc.__traceback__))
                fh.write("".join("  " + l + "\n"
                                 for l in tb.strip().splitlines()[-6:]))
    except Exception:
        pass
    if on_record:
        try:
            on_record(where, msg, context)
        except Exception:
            pass
    return msg


def recent(limit=30):
    """Ultimas linhas do arquivo, para a interface mostrar sem abrir o disco."""
    try:
        with open(PATH, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read().strip().splitlines()[-limit:]
    except OSError:
        return []


def count_today():
    hoje = datetime.now().strftime("%Y-%m-%d")
    return sum(1 for l in recent(400) if l.startswith(hoje))
