DUNE — быстрый старт

1. В Discord Developer Portal включи Bot -> Privileged Gateway Intents -> Message Content Intent.
2. Скопируй .env.example в .env и заполни токен, ID сервера, модераторов, каналов.
3. На Debian 13:
   sudo apt install -y python3 python3-venv python3-pip
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
4. Запусти тесты (необязательно):
   pip install -r requirements-dev.txt
   pytest -q
5. Запуск вручную:
   python main.py

Подробная инструкция и все команды — в README.md.
