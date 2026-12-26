# tiddl 3.x exige Python >= 3.13 (sur 3.12, pip retombe silencieusement sur tiddl 2.8.0)
FROM python:3.13-slim

ARG PUID=1000
ARG PGID=1000

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    TIDDL_PATH=/config \
    QOBUZ_PATH=/config \
    MUSIC_ROOT=/music

# `upgrade` : récupère les correctifs de sécurité Debian publiés depuis la construction de l'image de base
RUN apt-get update \
 && apt-get -y upgrade \
 && apt-get install -y --no-install-recommends ffmpeg \
 && rm -rf /var/lib/apt/lists/*

# pip est désinstallé dans la même couche : inutile à l'exécution, et il embarque
# des copies vendorisées (urllib3, msgpack, setuptools) que ni nous ni Dependabot ne pouvons mettre à jour
COPY requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt \
 && pip uninstall -y pip \
 && rm -rf /root/.cache

# Garde-fou "piège facebookUid" : idempotent, sans effet sur tiddl 3.x (déjà Optional)
COPY patch_facebookuid.py /tmp/patch_facebookuid.py
RUN python /tmp/patch_facebookuid.py && rm /tmp/patch_facebookuid.py \
 && tiddl --help >/dev/null \
 && python -c "import qobuz_dl; assert qobuz_dl.__version__ == '2.7.4'"

RUN groupadd -g ${PGID} resonance \
 && useradd -u ${PUID} -g ${PGID} -m resonance \
 && mkdir -p /config /music \
 && chown -R resonance:resonance /config /music

WORKDIR /srv
COPY app/ /srv/app/
USER resonance
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8080/api/health')"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log"]
