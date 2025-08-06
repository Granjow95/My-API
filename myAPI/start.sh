#!/bin/bash

VENV_DIR="venv"

if [ ! -d "$VENV_DIR" ]; then
  echo "📦 Création du virtualenv '$VENV_DIR'..."
  python3 -m venv $VENV_DIR
fi

echo "🚀 Activation du virtualenv..."
source $VENV_DIR/bin/activate

echo "📥 Installation des requirements..."
pip install -r requirements.txt --break-system-packages

echo "🔥 Lancement de Uvicorn..."
uvicorn main:app --reload
