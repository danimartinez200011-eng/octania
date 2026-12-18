# Despliegue en Render (plan free) o cualquier host que ejecute contenedores.
FROM python:3.12-slim

# Dependencias del sistema para descargar fuentes HTTPS.
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Persistencia opcional: en Render se puede montar un volumen o usar la BBDD en
# memoria/temporal. Por defecto usamos sqlite en /app/data, que el servicio
# gratuito puede perder entre arranques; eso solo hace perder el historial de
# predicciones resueltas, no la previsión actual.
ENV PYTHONUNBUFFERED=1
ENV PORT=8077

EXPOSE 8077

# El healthcheck lo hace Render con healthCheckPath: /api/health.
COPY startup.sh /app/startup.sh
RUN chmod +x /app/startup.sh
CMD ["/app/startup.sh"]
