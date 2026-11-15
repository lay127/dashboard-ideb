# 1. Imagem base oficial do Python
FROM python:3.12-slim

# 2. Diretório de trabalho dentro do contêiner
WORKDIR /app

# 3. Instala as dependências primeiro (aproveita o cache do Docker)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 4. Copia o restante do projeto
COPY . .

# 5. Porta padrão do Streamlit
EXPOSE 8501

# 6. Comando para rodar a aplicação
CMD ["streamlit", "run", "app.py", "--server.port=8501", "--server.address=0.0.0.0"]
