FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY . .
RUN pip install --no-cache-dir -r app/requirements.txt
ENV REELKIT_DATA=/data
VOLUME /data
EXPOSE 8000
CMD ["uvicorn","server:app","--app-dir","app","--host","0.0.0.0","--port","8000"]
