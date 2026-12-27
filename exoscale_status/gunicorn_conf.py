"""Gunicorn settings: gunicorn -c python:exoscale_status.gunicorn_conf"""

wsgi_app = "exoscale_status.web:create_app()"
bind = "0.0.0.0:6000"

workers = 2
threads = 4

# Must exceed the slowest StatusPal fetch: 3 attempts of 5 s to connect and 5 s to read.
timeout = 45
graceful_timeout = 10
keepalive = 5

# Recycle the workers regularly to bound memory growth.
max_requests = 500
max_requests_jitter = 50

# Refuse abnormally large requests.
limit_request_line = 4094
limit_request_field_size = 4094
limit_request_fields = 50

# Remote administration of gunicorn: unused, so not exposed.
control_socket_disable = True
