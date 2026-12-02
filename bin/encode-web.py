import base64, errno, hashlib, json, os, pty, re, select, subprocess, sys, tempfile, termios, time
from pathlib import Path


def encode(argv, env, password):
    if not re.fullmatch(r'[A-Za-z0-9_-]+', password):
        raise ValueError('Unexpected generated password format')
    master, slave = pty.openpty()
    try:
        attrs = termios.tcgetattr(slave)
        attrs[3] &= ~termios.ECHO
        termios.tcsetattr(slave, termios.TCSANOW, attrs)
        os.write(master, (password + '\n' + password + '\n').encode())
        with subprocess.Popen(argv, stdin=slave, stdout=slave, stderr=slave, env=env) as process:
            os.close(slave)
            slave = None
            try:
                output = bytearray()
                deadline = time.monotonic() + 60
                while select.select([master], [], [], max(0, deadline - time.monotonic()))[0]:
                    try:
                        chunk = os.read(master, 8192)
                    except OSError as exc:
                        if exc.errno != errno.EIO:
                            raise
                        break
                    if not chunk:
                        break
                    output.extend(chunk)
                    if len(output) > 65536 or time.monotonic() >= deadline:
                        raise ValueError('Liberty output or time limit exceeded')
                if process.wait(timeout=max(0.01, deadline - time.monotonic())):
                    raise ValueError('Liberty encode failed')
                results = set(re.findall(rb'\{aes\}[A-Za-z0-9+/=]+', output))
                if len(results) != 1:
                    raise ValueError('Liberty returned no unique AES result')
                return results.pop().decode('ascii')
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
    finally:
        os.close(master)
        if slave is not None:
            os.close(slave)


def main():
    os.umask(0o077)
    directory = Path(sys.argv[1])
    mq = Path(sys.argv[2])
    key = base64.b64encode(hashlib.sha256(os.environ.pop('FOURVM_AES').encode()).digest()).decode()
    values = json.loads(os.environ.pop('FOURVM_WEB_SECRETS'))
    parent = mq / 'java/jre64'
    java_home = parent / 'jre' if (parent / 'jre/bin/java').is_file() else parent
    if not os.access(java_home / 'bin/java', os.X_OK):
        raise ValueError('IBM Java executable is unavailable')
    target = directory / 'mqweb-aes.xml'
    document = f'<server><variable name="wlp.aes.encryption.key" value="{key}"/></server>\n'
    if target.is_symlink() or (target.exists() and (not target.is_file()
            or target.stat().st_mode & 0o077 or target.read_text() != document)):
        raise ValueError('Existing Liberty key file differs or is unprotected')
    with tempfile.TemporaryDirectory(prefix='.aes-', dir=directory) as work:
        config = Path(work) / 'aes.xml'
        config.write_text(document)
        argv = [str(mq / 'web/bin/securityUtility'), 'encode', '--encoding=aes',
                '--aesConfigFile=' + str(config)]
        env = dict(os.environ, JAVA_HOME=str(java_home), LC_ALL='C')
        encoded = {name: encode(argv, env, password) for name, password in values.items()}
        if not target.exists():
            os.link(config, target)
    print(json.dumps(encoded))


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        sys.exit('STOP: Liberty AES setup failed (' + type(exc).__name__ + ')')
