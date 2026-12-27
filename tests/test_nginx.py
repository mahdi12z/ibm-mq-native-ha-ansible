import pathlib
import shutil
import subprocess
import tempfile
import unittest

from jinja2 import Environment, FileSystemLoader, StrictUndefined


ROOT = pathlib.Path(__file__).resolve().parents[1]
NGINX = shutil.which("nginx")


@unittest.skipUnless(NGINX, "nginx executable unavailable")
class NginxSyntaxTests(unittest.TestCase):

    def test_rendered_configuration_passes_nginx_syntax(self):
        with tempfile.TemporaryDirectory() as td:
            d = pathlib.Path(td)

            subprocess.run(
                [
                    "openssl", "req", "-x509",
                    "-newkey", "rsa:2048",
                    "-nodes", "-days", "1",
                    "-subj", "/CN=mq.example.internal",
                    "-keyout", str(d / "frontend.key"),
                    "-out", str(d / "frontend.crt"),
                ],
                check=True,
                capture_output=True,
            )

            shutil.copy(
                d / "frontend.crt",
                d / "backend-ca.crt",
            )

            env = Environment(
                loader=FileSystemLoader(str(ROOT / "templates")),
                undefined=StrictUndefined,
            )

            config = env.get_template(
                "ibmmq-web.conf.j2"
            ).render(
                nginx_public_fqdn="mq.example.internal",
                nginx_https_port=18443,
                mqweb_backend_tls_name="ibmmq-backend.internal",
                mqweb_port=9443,
                nginx_tls_dir=td,
                nginx_log_dir=td,
                mqweb_backend_nodes=[
                    {"address": f"192.0.2.{i}"}
                    for i in range(1, 4)
                ],
            )

            status = env.get_template(
                "nginx-prometheus-status.conf.j2"
            ).render(
                nginx_status_bind_address="0.0.0.0",
                nginx_status_port=18080,
                nginx_status_path="/stub_status",
                nginx_status_allowed_cidrs=[
                    "127.0.0.1/32",
                    "::1/128",
                ],
            )

            (d / "nginx.conf").write_text(
                f"pid {td}/nginx.pid; "
                f"error_log {td}/error.log; "
                "events {} http { "
                f"access_log off; "
                f"client_body_temp_path {td}/client; "
                f"proxy_temp_path {td}/proxy; "
                f"fastcgi_temp_path {td}/fastcgi; "
                f"uwsgi_temp_path {td}/uwsgi; "
                f"scgi_temp_path {td}/scgi; "
                f"{config} {status} }}"
            )

            subprocess.run(
                [
                    NGINX,
                    "-t",
                    "-p", td + "/",
                    "-c", str(d / "nginx.conf"),
                ],
                check=True,
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
