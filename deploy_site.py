import os
import sys
from ssh_config import connect_ssh, exec_sudo

if sys.platform == 'win32':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except AttributeError:
        pass

local_mb_dir = os.path.join(os.path.dirname(__file__), "mb-site")

def deploy_mb_site():
    print("Connexion SSH par clé...")
    client, settings = connect_ssh(timeout=15)
    print(f"Connecté à {settings['host']}:{settings['port']} ({settings['username']})")
    
    sftp = client.open_sftp()
    
    # Create remote temp directory
    remote_tmp_dir = "/tmp/mb_site_upload"
    client.exec_command(f"rm -rf {remote_tmp_dir} && mkdir -p {remote_tmp_dir}")
    
    print("Envoi des fichiers de mb-site...")
    for root, dirs, files in os.walk(local_mb_dir):
        rel_path = os.path.relpath(root, local_mb_dir)
        remote_path = remote_tmp_dir if rel_path == "." else f"{remote_tmp_dir}/{rel_path.replace(os.sep, '/')}"
        
        # Ensure remote dir exists
        try:
            sftp.mkdir(remote_path)
        except IOError:
            pass
            
        for file in files:
            local_file = os.path.join(root, file)
            remote_file = f"{remote_path}/{file}"
            sftp.put(local_file, remote_file)
            
    sftp.close()
    print("Fichiers transférés dans /tmp. Synchronisation vers /var/www/html...")
    
    cmd = f"sudo -S sh -c 'cp -r {remote_tmp_dir}/* /var/www/html/ && chown -R www-data:www-data /var/www/html && rm -rf {remote_tmp_dir}'"
    exit_status, out, err = exec_sudo(client, cmd, settings)
    
    if exit_status == 0:
        print("✅ Synchronisation réussie vers /var/www/html !")
    else:
        print("❌ Erreur lors de la synchronisation :", err)
        
    client.close()

if __name__ == "__main__":
    deploy_mb_site()
