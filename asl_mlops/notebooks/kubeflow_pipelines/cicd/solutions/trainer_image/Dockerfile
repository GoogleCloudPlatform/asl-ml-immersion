FROM python:3.12-slim
RUN pip install --no-cache-dir \
    "scikit-learn==1.6.*" "numpy<2" pandas gcsfs fire cloudml-hypertune
WORKDIR /app
COPY train.py .

ENTRYPOINT ["python", "train.py"]
