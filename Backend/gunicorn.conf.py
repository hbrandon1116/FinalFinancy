"""Configuración de gunicorn para Render (plan gratuito: 512 MB, 0.1 CPU).

gunicorn lee este archivo automáticamente porque el comando de arranque se
ejecuta desde Backend/. Sin él, gunicorn usa 1 worker síncrono y atiende las
peticiones una por una: con la API esperando a Supabase, el frontend (que lanza
varias peticiones a la vez al cargar) se ve muy lento.

Mucho del tiempo de cada petición es espera de red hacia la base de datos, así
que se usan hilos (gthread) en lugar de más procesos: concurrencia sin gastar
memoria. Se mantiene 1 worker para que el rate limiting (cache en memoria) siga
siendo coherente y no se agote la RAM.
"""

import os

bind = f"0.0.0.0:{os.getenv('PORT', '10000')}"
worker_class = "gthread"
workers = int(os.getenv("WEB_CONCURRENCY", "1"))
threads = int(os.getenv("WEB_THREADS", "6"))
timeout = 60
graceful_timeout = 30
keepalive = 30
# Carga Django una vez antes de crear los workers: arranque en frío más rápido.
preload_app = True
# El directorio temporal por defecto puede ser lento en contenedores.
worker_tmp_dir = "/dev/shm"
