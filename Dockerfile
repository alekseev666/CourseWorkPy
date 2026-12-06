FROM python:3.12-slim
WORKDIR /app
COPY requirements-web.txt ./
RUN pip install --no-cache-dir -r requirements-web.txt
COPY core ./core
COPY storage ./storage
COPY web ./web
COPY examples ./examples
RUN mkdir -p /app/data
EXPOSE 6080
CMD ["python", "-m", "uvicorn", "web.api:app", "--host", "0.0.0.0", "--port", "6080"]
