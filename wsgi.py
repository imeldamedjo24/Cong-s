"""Point d'entrée WSGI : utilisé par un serveur de production pour lancer l'application."""

from app import create_app

application = create_app()
