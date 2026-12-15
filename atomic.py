# -*- coding: utf-8 -*-
"""Gravacao que nao corrompe: .tmp -> fsync -> os.replace.

Se a energia cair ou o app travar no meio, sobra so o .tmp; o arquivo de
verdade continua inteiro (o antigo ou o novo, nunca meio a meio).

No Windows o os.replace falha com PermissionError quando outro processo esta
com o destino aberto por um instante (antivirus, indexador, o Explorer
gerando miniatura). Por isso a troca e tentada algumas vezes antes de desistir.
"""
import errno
import json
import os
import shutil
import time
from datetime import datetime


def replace(tmp, dst, tries=6, wait=0.25):
    for i in range(tries):
        try:
            os.replace(tmp, dst)
            return
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(wait * (i + 1))
        except OSError as e:
            # Discos diferentes (a fila pode morar num disco externo e o
            # temporario pode estar no C:): o rename nao atravessa volumes.
            # Copia para o lado do destino e troca la, que volta a ser atomico.
            if getattr(e, "winerror", None) != 17 and e.errno != errno.EXDEV:
                raise
            perto = dst + ".tmp-outro-disco"
            shutil.copy2(tmp, perto)
            os.replace(perto, dst)
            os.remove(tmp)
            return


def write_text(path, text, encoding="utf-8"):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding=encoding) as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    replace(tmp, path)


def write_json(path, obj, **kw):
    kw.setdefault("ensure_ascii", False)
    write_text(path, json.dumps(obj, **kw))


def daily_backup(path, folder, keep=14):
    """Copia `path` para folder/<nome>-AAAAMMDD<ext> uma vez por dia e guarda
    os `keep` mais recentes. Nunca levanta: backup nao pode derrubar um save."""
    try:
        if not os.path.exists(path) or os.path.getsize(path) == 0:
            return None
        stem, ext = os.path.splitext(os.path.basename(path))
        dst = os.path.join(folder, "%s-%s%s" % (stem, datetime.now().strftime("%Y%m%d"), ext))
        if os.path.exists(dst):
            return None
        os.makedirs(folder, exist_ok=True)
        shutil.copy2(path, dst + ".tmp")
        replace(dst + ".tmp", dst)
        old = sorted(f for f in os.listdir(folder)
                     if f.startswith(stem + "-") and f.endswith(ext))
        for f in old[:-keep]:
            try:
                os.remove(os.path.join(folder, f))
            except OSError:
                pass
        return dst
    except Exception:
        return None
