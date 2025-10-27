import os

BASE_DIR = os.path.dirname(os.path.dirname(__file__))

DATABASE = os.path.join(BASE_DIR, "users.db")

USE_SSL = True
SSL_CERT = os.path.join(BASE_DIR, "cert.pem")
SSL_KEY = os.path.join(BASE_DIR, "key.pem")

USERS_AMMOUNT_IF_TEST = 1000
