# -*- coding: utf-8 -*-
"""Lock de arquivo entre processos.

A GUI e a rodada de fundo (--run) gravam o mesmo queue_data.csv sem combinar nada. Ate
hoje a defesa foi pedir ao usuario que fechasse o app antes de qualquer escrita -
o que e constrangedor e nao escala.

Implementado com O_CREAT|O_EXCL, que no Windows e atomico: ou o processo cria o
arquivo de lock, ou descobre que alguem ja tem. Um lock velho (processo morto
sem limpar) e ignorado depois de `stale`, senao uma queda deixaria o app
travado para sempre.

Se chamava filelock.py. O nome colidia com o pacote filelock do PyPI,
que o huggingface_hub carrega: rodar qualquer script a partir desta
pasta fazia o import cair AQUI em vez de no pacote, e o Whisper nem
chegava a abrir. Modulo na raiz nunca deve ter nome de pacote conhecido.
"""
import errno
import os
import time


class LockTimeout(Exception):
    pass


class FileLock(object):
    """with FileLock(caminho): ...  - serializa escritas entre processos."""

    def __init__(self, target, timeout=10.0, poll=0.08, stale=60.0):
        self.path = target + ".lock"
        self.timeout = timeout
        self.poll = poll
        self.stale = stale
        self.fd = None

    def _stale(self):
        """O lock e de um processo que morreu sem limpar?"""
        try:
            return (time.time() - os.path.getmtime(self.path)) > self.stale
        except OSError:
            return False

    def acquire(self):
        limite = time.time() + self.timeout
        while True:
            try:
                self.fd = os.open(self.path,
                                  os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(self.fd, str(os.getpid()).encode("ascii"))
                return self
            except OSError as e:
                if e.errno != errno.EEXIST:
                    raise
                if self._stale():
                    try:
                        os.remove(self.path)
                        continue
                    except OSError:
                        pass
                if time.time() >= limite:
                    raise LockTimeout(
                        "outro processo esta escrevendo em %s ha mais de %.0fs"
                        % (os.path.basename(self.path), self.timeout))
                time.sleep(self.poll)

    def release(self):
        if self.fd is not None:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = None
        try:
            os.remove(self.path)
        except OSError:
            pass

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *exc):
        self.release()
        return False
