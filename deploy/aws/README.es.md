# Demo de HealthCore en AWS EC2 con CI/CD de GitHub Actions (guía para aprender)

> **Render sigue siendo el despliegue principal de producción** (`render.yaml`).
> AWS es una **demo opcional** para practicar DevSecOps: el mismo contenedor
> (`deploy/single-container/Dockerfile`) desplegado en una sola máquina EC2 por
> un pipeline de GitHub Actions. El frontend de Vercel puede apuntar a cualquiera
> de los dos backends.
>
> Nada de esta carpeta crea recursos en AWS por sí solo. El despliegue está
> **apagado por defecto**: solo corre en push a `main` y si la variable del
> repositorio `AWS_DEPLOY_ENABLED` vale `true`.
>
> Versión corta en inglés: [`README.md`](./README.md).

## Cómo leer esta guía

Cada paso tiene tres partes: **el concepto** (qué es y por qué lo hacemos así),
**qué hacer** (en la consola de AWS o con la CLI) y **cómo comprobarlo**.
Hazlos en orden. Los valores secretos los pegas tú; nunca los subas al repo ni los pegues en un chat.

---

## Paso 0. Costes: antes de tocar nada

**Concepto.** AWS cobra por uso. La capa gratuita depende del tipo de cuenta:
las cuentas creadas desde mediados de julio de 2025 entran en el **plan gratuito
basado en créditos** (créditos durante un máximo de 6 meses), en lugar de los
12 meses gratis clásicos. Por eso hay que mirar tu propia consola, no fiarse de
una regla general. Un **Budget** (presupuesto) de AWS Budgets vigila el gasto y
te avisa por correo cuando se acerca a un límite; crear presupuestos básicos es gratis.

**Qué hacer.**
1. Entra en **Billing and Cost Management → Free Tier** y mira qué plan tiene tu cuenta y cuánto crédito o qué horas te quedan.
2. Ve a **Billing → Budgets → Create budget**, elige una plantilla de presupuesto mensual de coste de **1 USD** y pon tu correo para la alerta. Hazlo **antes** de crear cualquier recurso.
3. Reglas de esta demo:
   - Solo **una** instancia **t3.micro** con disco de 8 GB.
   - **No** crear: balanceador de carga (ALB, unos 16 USD/mes), NAT gateway, Fargate, App Runner, EKS (unos 73 USD/mes por clúster) ni Secrets Manager (cobra por secreto). Usamos Parameter Store y SSM, que en su versión estándar no cuestan.
   - Las direcciones **IPv4 públicas** se cobran por hora desde febrero de 2024 (unos 3,6 USD/mes si no están cubiertas). Comprueba si tu plan lo cubre.
4. Al terminar la demo, **para o termina** la instancia. Parada sigue pagando el disco; terminada y sin Elastic IP, no paga nada.

**Cómo comprobarlo.** En Budgets aparece el presupuesto de 1 USD con tu alerta, y en Free Tier sabes qué plan tienes.

---

## Paso 1. Entender las piezas

**Concepto.**
- **IAM** (Identity and Access Management) es el servicio que decide **quién** puede hacer **qué** en tu cuenta. Todo permiso se escribe en una **política**: un documento JSON con acciones permitidas o denegadas.
- Un **usuario IAM** es una identidad con contraseña o claves de larga duración. Un **rol IAM** es una identidad **sin claves fijas**: alguien de confianza la "asume" y recibe credenciales temporales que caducan. Por eso usamos roles: si algo se filtra, caduca solo.
- **OIDC** (OpenID Connect) permite que GitHub demuestre a AWS "soy el workflow del repo GallaGit/Healthcore en la rama main" con un token firmado y de corta vida. AWS confía en ese token y deja asumir el rol. Así **no guardamos claves de AWS en GitHub**.
- **EC2** es una máquina virtual en AWS. Aquí corre Docker con el contenedor de HealthCore.
- **SSM** (AWS Systems Manager) permite ejecutar comandos en la instancia **sin abrir SSH** (sin puerto 22). El agente de SSM de la máquina se conecta hacia fuera a AWS, así que no hace falta entrar en ella.
- **Parameter Store** (dentro de SSM) guarda configuración y secretos. Los de tipo **SecureString** se guardan cifrados. Lo usamos en vez de Secrets Manager porque no cobra por parámetro.
- **GHCR** (GitHub Container Registry, `ghcr.io`) guarda imágenes Docker. El pipeline publica ahí la imagen y la instancia la descarga.

**El recorrido completo.**
```
push a main → GitHub Actions: lint → tests → build imagen → Trivy → push a GHCR
            → (si AWS_DEPLOY_ENABLED=true) OIDC → rol IAM → SSM send-command
            → la EC2 ejecuta deploy.sh → lee Parameter Store → descarga la imagen → /health
```

---

## Paso 2. Proveedor OIDC de GitHub en IAM

**Concepto.** Para que AWS acepte los tokens de GitHub, primero hay que registrar
a GitHub como **proveedor de identidad OIDC** en la cuenta. Se hace una sola vez por cuenta.

**Qué hacer.** En **IAM → Identity providers → Add provider**: tipo *OpenID Connect*,
URL `https://token.actions.githubusercontent.com`, audiencia `sts.amazonaws.com`.
O con la CLI:
```bash
aws iam create-open-id-connect-provider \
  --url https://token.actions.githubusercontent.com \
  --client-id-list sts.amazonaws.com
```

**Cómo comprobarlo.** El proveedor aparece en la lista con la audiencia `sts.amazonaws.com`.

---

## Paso 3. Rol que usará GitHub Actions

**Concepto.** Este rol tiene dos documentos:
- La **política de confianza** dice **quién** puede asumir el rol. La nuestra (`iam/github-oidc-trust-policy.json`) solo acepta el repo `GallaGit/Healthcore` y solo la rama `main` (`sub` = `repo:GallaGit/Healthcore:ref:refs/heads/main`), con audiencia `sts.amazonaws.com`. Una PR o un fork no pueden asumirlo.
- La **política de permisos** dice **qué** puede hacer. La nuestra (`iam/github-deploy-policy.json`) solo permite lanzar el documento `AWS-RunShellScript` de SSM sobre instancias con la etiqueta `Project=healthcore`, y leer el resultado. No puede crear, borrar ni leer secretos.

**Qué hacer.** Sustituye `<ACCOUNT_ID>` por tu número de cuenta (12 dígitos):
```bash
sed 's/<ACCOUNT_ID>/<ACCOUNT_ID>/g' deploy/aws/iam/github-oidc-trust-policy.json > /tmp/trust.json
aws iam create-role --role-name healthcore-github-deploy --assume-role-policy-document file:///tmp/trust.json
sed 's/<ACCOUNT_ID>/<ACCOUNT_ID>/g' deploy/aws/iam/github-deploy-policy.json > /tmp/deploy.json
aws iam put-role-policy --role-name healthcore-github-deploy \
  --policy-name healthcore-ssm-deploy --policy-document file:///tmp/deploy.json
```
Apunta el ARN del rol: `arn:aws:iam::<ACCOUNT_ID>:role/healthcore-github-deploy`.

**Cómo comprobarlo.** En IAM → Roles → `healthcore-github-deploy`: la pestaña *Trust relationships* muestra el `sub` de main, y *Permissions* solo la política `healthcore-ssm-deploy`.

---

## Paso 4. Rol de la instancia EC2

**Concepto.** La máquina también necesita permisos, y se los damos con un rol
(a través de un **instance profile**), no con claves guardadas en disco.
Necesita dos cosas: la política gestionada `AmazonSSMManagedInstanceCore`
(para que SSM pueda hablar con ella) y permiso para **leer solo** los parámetros
`/healthcore/*` y descifrarlos a través de SSM (`iam/ec2-instance-policy.json`).

**Qué hacer.** Sustituye `<ACCOUNT_ID>` y `<REGION>` (por ejemplo `eu-west-1`):
```bash
aws iam create-role --role-name healthcore-ec2 \
  --assume-role-policy-document '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"ec2.amazonaws.com"},"Action":"sts:AssumeRole"}]}'
aws iam attach-role-policy --role-name healthcore-ec2 \
  --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore
sed -e 's/<ACCOUNT_ID>/<ACCOUNT_ID>/g' -e 's/<REGION>/<REGION>/g' deploy/aws/iam/ec2-instance-policy.json > /tmp/ec2.json
aws iam put-role-policy --role-name healthcore-ec2 \
  --policy-name healthcore-read-parameters --policy-document file:///tmp/ec2.json
aws iam create-instance-profile --instance-profile-name healthcore-ec2
aws iam add-role-to-instance-profile --instance-profile-name healthcore-ec2 --role-name healthcore-ec2
```

**Cómo comprobarlo.** IAM → Roles → `healthcore-ec2` tiene las dos políticas, y el instance profile existe.

---

## Paso 5. Lanzar la instancia

**Concepto.** Una instancia EC2 arranca desde una imagen (AMI). El **user data**
es un script que se ejecuta solo en el primer arranque: aquí instala Docker,
activa el agente SSM y crea 1 GB de swap, porque 1 GB de RAM es justo para la
API, el MCP y Celery. El **security group** es el cortafuegos de la instancia.
La **etiqueta** `Project=healthcore` es lo que permite al rol de GitHub actuar solo sobre esta máquina.

**Qué hacer.** En **EC2 → Launch instance**:
1. Nombre `healthcore-demo`, AMI **Amazon Linux 2023**, tipo **t3.micro**, disco 8 GB gp3.
2. Par de claves: **sin clave SSH** (no hace falta, entramos por SSM).
3. Security group: permitir **TCP 80** desde Internet (y 443 si luego usas Caddy). **No** abrir el 22.
4. *Advanced details* → IAM instance profile: `healthcore-ec2`. User data: pega el contenido de `deploy/aws/user-data.sh`.
5. Añade la etiqueta `Project` = `healthcore`.
6. Lanza y copia la IP pública.

**Cómo comprobarlo.** En **Systems Manager → Fleet Manager** la instancia aparece como *Online* (puede tardar unos minutos). Con SSM Session Manager puedes abrir una terminal y ver `docker --version` y `swapon --show`.

---

## Paso 6. Guardar los secretos en Parameter Store

**Concepto.** El contenedor necesita las mismas variables que en Render. En vez
de un `.env` en la máquina, las guardamos cifradas en Parameter Store bajo
`/healthcore/prod/`. `deploy.sh` las lee con el rol de la instancia y escribe
`/etc/healthcore/env` con permisos 600 (solo root), fuera del repositorio. El script nunca imprime los valores.

**Qué hacer.** Una por variable, desde tu PC o desde AWS CloudShell. Son las de
`render.yaml`: `SECRET_KEY`, `OAUTH_JWT_PRIVATE_KEY_PEM`, `AGENT_TOOL_CLIENT_SECRET`,
`MCP_BACKEND_CLIENT_SECRET`, `TELEMETRY_INGEST_KEY`, `DATABASE_URL`, `REDIS_URL`,
`QDRANT_URL`, `QDRANT_API_KEY`, `LLM_API_KEY`, `LLM_MODEL`, `EMBEDDING_API_KEY`,
`EMBEDDING_MODEL`, `EMBEDDING_DIM`, `CORS_ORIGINS`, `FRONTEND_BASE_URL`,
`BOOTSTRAP_ADMIN_EMAIL`, `BOOTSTRAP_ADMIN_PASSWORD`, y opcionales `RESEND_API_KEY` y `EMAIL_FROM`.
Además `OAUTH_ISSUER_URL`, que en Render se deduce sola y aquí hay que ponerla.
```bash
aws ssm put-parameter --type SecureString --name /healthcore/prod/SECRET_KEY --value '<pega-tu-valor>'
aws ssm put-parameter --type SecureString --name /healthcore/prod/OAUTH_ISSUER_URL --value 'http://<ip-publica-o-dominio>'
```
La clave PEM puede ir tal cual (con saltos de línea) o en una línea con `\n`.
Los valores por defecto no secretos (`APP_ENV=production`, `CELERY_POOL=solo`, etc.) los añade `deploy.sh` si no están.

**Cómo comprobarlo.** `aws ssm get-parameters-by-path --path /healthcore/prod/ --query 'Parameters[].Name'` lista los **nombres** (sin `--with-decryption` no muestra valores).

---

## Paso 7. Que la instancia pueda descargar la imagen de GHCR

**Concepto.** La primera vez que el workflow corre en `main`, publica
`ghcr.io/gallagit/healthcore-api`. Un paquete nuevo en GHCR suele nacer
**privado**, y entonces la instancia necesitaría un token para descargarlo.
Lo más simple para una demo es hacerlo **público** (el código ya es público).

**Qué hacer.** GitHub → tu perfil → **Packages** → `healthcore-api` → *Package settings* → *Change visibility* → **Public**.
Si prefieres dejarlo privado, guarda un token con permiso `read:packages`:
```bash
aws ssm put-parameter --type String --name /healthcore/ghcr/username --value 'GallaGit'
aws ssm put-parameter --type SecureString --name /healthcore/ghcr/token --value '<tu-token>'
```

**Cómo comprobarlo.** La página del paquete indica *Public*, o existen los dos parámetros `/healthcore/ghcr/*`.

---

## Paso 8. Variables del repositorio en GitHub

**Concepto.** Las **variables** del repositorio son valores de configuración
visibles en los logs, a diferencia de los **secretos**. El ARN del rol y la
región no son secretos, así que van como variables. `AWS_DEPLOY_ENABLED` es el interruptor del despliegue.

**Qué hacer.** En `GallaGit/Healthcore` → **Settings → Secrets and variables → Actions → Variables**:
- `AWS_ROLE_ARN` = `arn:aws:iam::<ACCOUNT_ID>:role/healthcore-github-deploy`
- `AWS_REGION` = `<REGION>`
- `AWS_DEPLOY_ENABLED` = `true` (solo cuando los pasos anteriores estén hechos)

Requisito previo: la PR #2 (imagen de un solo contenedor) y esta PR fusionadas en `main`.

**Cómo comprobarlo.** Lanza el workflow desde **Actions** o haz un push a `main`. El job *Deploy to EC2 via SSM* aparece (antes salía como *skipped*) y termina con `healthy: /health answered`.

---

## Paso 9. Verificar la aplicación

**Concepto.** `/health` es la ruta sin autenticación que dice si la API está viva.

**Qué hacer.** Abre `http://<ip-publica>/health`. Si quieres que el backoffice de Vercel use este backend, cambia `NEXT_PUBLIC_HEALTHCORE_API_URL` a esta URL y vuelve a desplegar Vercel; para volver a Render, pon otra vez la URL de Render. En ese caso ajusta también `CORS_ORIGINS` en Parameter Store y redespliega.

**Cómo comprobarlo.** `/health` responde `{"status":"ok","service":"healthcore-api"}` y el login del backoffice funciona.

---

## Paso 10. Apagar para no pagar

**Qué hacer.** Pon `AWS_DEPLOY_ENABLED` = `false`. Luego termina la instancia:
```bash
aws ec2 terminate-instances --instance-ids <INSTANCE_ID>
```
Si ya no los necesitas, borra los parámetros, los roles y el security group.

**Cómo comprobarlo.** La instancia aparece como *Terminated* y en los días siguientes el Budget sigue en 0 USD o casi.

---

## Qué hace cada job del workflow

Archivo: `.github/workflows/aws-ec2-cicd.yml`. Corre en cada PR, en cada push a `main` y a mano.

| Job | Qué hace | Por qué |
| --- | --- | --- |
| `lint` | Pasa `ruff` (errores de sintaxis y nombres no definidos) y `bash -n` a los scripts | Detecta errores básicos antes de gastar tiempo en tests o builds. No usa todas las reglas de ruff porque el código ya tenía avisos antiguos |
| `test` | `uv run pytest` y los tests unitarios del backoffice | No se construye ni despliega nada si algo se rompe |
| `image` | Construye la imagen, la escanea con **Trivy** (sube el informe SARIF a *code scanning* y falla si hay vulnerabilidades CRITICAL con arreglo), y solo en `main` la sube a GHCR con las etiquetas del commit y `latest` | La imagen que llega a producción está analizada; GHCR usa el `GITHUB_TOKEN`, sin claves extra |
| `k8s` | Crea un clúster **kind** (Kubernetes temporal dentro del runner) y valida `deploy/k8s/` con `kubectl apply --dry-run=server` | Demuestra Kubernetes sin pagar un clúster EKS |
| `deploy` | Solo en push a `main` y con `AWS_DEPLOY_ENABLED=true`: pide el token OIDC, asume el rol y manda `deploy.sh` a la instancia por SSM | Despliegue sin claves guardadas y sin SSH |

Cada job declara solo los permisos que necesita (*least privilege*): por ejemplo, `packages: write` solo está en `image`, e `id-token: write` solo en `deploy`.

**Dependabot** (`.github/dependabot.yml`) abre cada semana PRs para actualizar dependencias de Python (uv), npm del backoffice, GitHub Actions y las imágenes Docker base.

## Kubernetes (`deploy/k8s/`)

Manifiestos mínimos de demostración: Namespace, ConfigMap (valores no secretos),
plantilla de Secret **solo con marcadores**, Deployment, Service y NetworkPolicy.
El Deployment corre como usuario 1000, sin root, con sistema de ficheros de solo
lectura (salvo `/tmp` y `data/process`), sin privilegios extra, con límites de
CPU/memoria y sondas en `/health`. No se despliegan en ningún clúster real.
