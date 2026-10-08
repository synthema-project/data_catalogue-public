FROM tiangolo/uvicorn-gunicorn-fastapi:python3.11-slim
WORKDIR /app
RUN mkdir data
COPY ./requirements.txt .
RUN python -m pip install --no-cache-dir -r ./requirements.txt
COPY . .
RUN python -c "import database; assert database.engine.dialect.driver == 'psycopg2'; print('Catalogue PostgreSQL driver import: OK')"
EXPOSE 83
ENV DATABASE_PATH=/app/data/database
CMD ["python", "main.py"]
