from ssh_config import connect_ssh

client, _ = connect_ssh(timeout=10)
stdin, stdout, stderr = client.exec_command('curl -sI -H "Host: baybay.mb-site.com" http://127.0.0.1/')
print("Nginx Output:")
print(stdout.read().decode('utf-8'))
client.close()
