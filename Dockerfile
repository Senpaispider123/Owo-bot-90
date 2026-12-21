FROM eclipse-temurin:21-jdk AS build
WORKDIR /build
RUN curl -fsSL --retry 3 https://github.com/lavalink-devs/Lavalink/releases/download/4.3.0/Lavalink.jar -o Lavalink.jar && jar xf Lavalink.jar BOOT-INF/lib
COPY VoiceBridge.java .
RUN mkdir -p BOOT-INF/classes && javac --release 17 -proc:none -classpath 'BOOT-INF/lib/*' -d BOOT-INF/classes VoiceBridge.java && jar uf Lavalink.jar BOOT-INF/classes
RUN mkdir plugins && curl -fsSL --retry 3 https://maven.lavalink.dev/releases/dev/lavalink/youtube/youtube-plugin/1.18.2/youtube-plugin-1.18.2.jar -o plugins/youtube-plugin.jar
RUN curl -fsSL --retry 3 https://github.com/lpaiu-cs/soundy-plugin/releases/download/v2.0.0/soundy-plugin-2.0.0.jar -o plugins/soundy-plugin-2.0.0.jar && jar tf plugins/soundy-plugin-2.0.0.jar >/dev/null

FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends openjdk-17-jre-headless ffmpeg espeak-ng libopus0 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY --from=build /build/Lavalink.jar /opt/music/
COPY --from=build /build/plugins /opt/music/plugins
COPY application.yml /opt/music/
COPY *.py ./
CMD ["python", "main.py"]
