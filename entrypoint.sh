#!/bin/bash

set -e

echo "Gerando e aplicando migrações..."
python manage.py makemigrations gameplay --noinput
python manage.py migrate --noinput

echo "Coletando arquivos estáticos..."
python manage.py collectstatic --noinput

echo "Iniciando Gunfight Lab na porta 8007..."
exec "$@"
