/** Splits what the admin typed, `192.168.1.10:3004`, with or without `http://`. */
export function splitAddress(text: string): { host: string; port: number } | null {
  const [, host, port] = /^(?:http:\/\/)?([a-z0-9.-]+)(?::(\d{1,5}))?\/?$/i.exec(text.trim()) ?? [];
  if (!host) return null;
  const number = port ? Number(port) : 3004;
  return number > 0 && number < 65536 ? { host, port: number } : null;
}

/** A complete file for a plain Nginx. Panels stay in the local network, also here. */
export const nginxConfig = (domain: string, host: string, port: number) => `server {
    listen 80;
    # listen [::]:80;        # nur mit IPv6
    server_name ${domain};
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl;
    # listen [::]:443 ssl;   # nur mit IPv6
    server_name ${domain};

    ssl_certificate     /etc/letsencrypt/live/${domain}/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/${domain}/privkey.pem;

    client_max_body_size 200m;

    location /panel {
        return 403;
    }

    location / {
        proxy_pass http://${host}:${port};
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_read_timeout 60s;
    }
}
`;
