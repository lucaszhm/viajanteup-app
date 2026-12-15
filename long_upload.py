# -*- coding: utf-8 -*-
"""Upload de videos LONGOS - sempre privados, sem agendamento.

Por que existe: o assistente de upload do Studio trava na etapa "Ad suitability"
enquanto o video ainda esta processando, e videos longos demoram. A API nao
passa por esse assistente: o video entra direto, privado, e voce termina os
ajustes no Studio quando quiser.

LIMITE REAL DA API: o objeto `status` do recurso video NAO tem nenhum campo de
self-certification / ad suitability (so privacyStatus, publishAt, license,
embeddable, publicStatsViewable, madeForKids, selfDeclaredMadeForKids e
containsSyntheticMedia). Ou seja: nao da para "aceitar tudo" pela API - o que
da para fazer e PULAR o questionario no momento do upload e responde-lo uma vez
so no Studio, na hora de publicar.

Este modulo nao encosta em queue_data.csv: videos longos ficam registrados em
long_uploads.csv, um arquivo separado.
"""
import csv
import os
import time
from datetime import datetime

from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

CHUNK = 8 * 1024 * 1024          # 8 MB por pedaco -> progresso e retomada
LOG_FIELDS = ["uploaded_at", "video_id", "title", "file", "size_mb", "studio_url"]


def default_title(filepath):
    """Nome do arquivo sem extensao. Serve so como rascunho - o titulo de
    verdade voce escreve antes de publicar (video sobe privado justamente
    para dar esse tempo)."""
    return os.path.splitext(os.path.basename(filepath))[0].strip()[:100]


def default_description(cfg, corpo=""):
    """A descricao padrao do canal (links de afiliado + redes), com o texto
    especifico do video no lugar de {corpo}.

    Os "Padroes de upload" do Studio NAO valem para a API - ela envia apenas o
    que mandarmos. Sem isto, um video longo subiria sem os links de afiliado.
    Usa replace() e nao format() de proposito: um '{' solto no template nao
    pode derrubar um upload.
    """
    tpl = cfg.get("long_default_description") or ""
    if not tpl:
        return corpo or ""
    return tpl.replace("{corpo}", corpo or "").strip()


def build_body(cfg, title, description=None, tags=None):
    # description=None -> usa o padrao do canal. "" (string vazia) tambem, para
    # que um campo em branco na GUI nao suba um video sem os links.
    if not (description or "").strip():
        description = default_description(cfg)
    return {
        "snippet": {
            "title": (title or "").strip()[:100],
            "description": description or "",
            "tags": tags or [],
            "categoryId": str(cfg.get("category_id", "19")),
            # O canal e pt-BR; marcar aqui evita o pt-PT que vinha de fora.
            "defaultLanguage": cfg.get("localization_source_language", "pt-BR"),
        },
        "status": {
            "privacyStatus": "private",       # SEMPRE privado, por design
            "selfDeclaredMadeForKids": bool(cfg.get("made_for_kids", False)),
            "license": "youtube",
            "embeddable": True,
        },
    }


def record(base_dir, video_id, title, filepath):
    """Anota o upload em long_uploads.csv (arquivo proprio, fora do manifesto)."""
    path = os.path.join(base_dir, "long_uploads.csv")
    new = not os.path.exists(path)
    try:
        size_mb = round(os.path.getsize(filepath) / (1024 * 1024), 1)
    except OSError:
        size_mb = ""
    try:
        with open(path, "a", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=LOG_FIELDS)
            if new:
                w.writeheader()
            w.writerow({
                "uploaded_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "video_id": video_id,
                "title": title,
                "file": os.path.basename(filepath),
                "size_mb": size_mb,
                "studio_url": "https://studio.youtube.com/video/%s/edit" % video_id,
            })
    except Exception:
        pass          # o registro e conveniencia; nunca derruba um upload feito


def upload_long(cfg, youtube, filepath, title=None, description=None, tags=None,
                on_progress=None, log=print, base_dir=None):
    """Sobe um video longo como PRIVADO. Retorna o video_id.

    on_progress(fracao 0..1) e chamado a cada pedaco enviado.
    """
    if not os.path.exists(filepath):
        raise FileNotFoundError("Arquivo nao encontrado: %s" % filepath)
    title = (title or default_title(filepath)).strip()
    if not title:
        raise ValueError("O video precisa de um titulo.")

    body = build_body(cfg, title, description, tags)
    size_mb = os.path.getsize(filepath) / (1024 * 1024)
    log("Subindo %s (%.1f MB) como PRIVADO: %r"
        % (os.path.basename(filepath), size_mb, title))

    media = MediaFileUpload(filepath, chunksize=CHUNK, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body,
                                      media_body=media)
    response, retries = None, 0
    while response is None:
        try:
            status, response = request.next_chunk()
            if status and on_progress:
                on_progress(status.progress())
        except HttpError as e:
            # 5xx e 429 sao transitorios: o upload resumable continua de onde parou.
            if (e.resp.status in (500, 502, 503, 504) or e.resp.status == 429) and retries < 6:
                retries += 1
                wait = min(2 ** retries, 60)
                log("Erro transitorio %s; tentando de novo em %ss" % (e.resp.status, wait))
                time.sleep(wait)
            else:
                raise
        except (ConnectionError, OSError) as e:
            if retries < 6:
                retries += 1
                wait = min(2 ** retries, 60)
                log("Conexao caiu (%s); retomando em %ss" % (e, wait))
                time.sleep(wait)
            else:
                raise

    video_id = response.get("id")
    if not video_id:
        raise RuntimeError("Upload nao retornou id: %s" % response)
    if on_progress:
        on_progress(1.0)
    log("OK (privado): https://studio.youtube.com/video/%s/edit" % video_id)
    if base_dir:
        record(base_dir, video_id, title, filepath)
    return video_id
