FROM debian:trixie-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    python3-pyside6.qtwidgets python3-psycopg qt6-qpa-plugins fonts-dejavu-core \
    tini xvfb xauth x11vnc openbox novnc websockify \
    && rm -rf /var/lib/apt/lists/*

RUN useradd --create-home --uid 1000 nam && mkdir -p /app/data && chown nam:nam /app/data
WORKDIR /app
COPY main.py dialogs.py highlight.py markov.py schemes.py scheme_files.py step_table.py storage.py app_log.py ./
COPY start-web.sh ./
COPY examples ./examples
COPY web/index.html /usr/share/novnc/index.html
USER nam
WORKDIR /app/data
EXPOSE 6080
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["xvfb-run", "-a", "-e", "/dev/stderr", "-s", "-screen 0 1120x760x24", "bash", "/app/start-web.sh"]
