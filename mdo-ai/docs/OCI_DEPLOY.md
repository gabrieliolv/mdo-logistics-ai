# Deploy do MDO Logistics AI na OCI

Este runbook prepara o fluxo:

```text
Docker local → OCI Container Registry (OCIR) → OCI Container Instances
             → VCN/subnet pública/NSG → http://<PUBLIC_IP>:8501
```

Nenhum recurso OCI é criado automaticamente por este projeto. Execute cada etapa apenas depois de conferir o compartment, a região, as permissões e o custo estimado no Console.

## Decisão de arquitetura

Para a demonstração do Challenge Alura, a opção recomendada é **OCI Container Instances**: executa um container sem administrar uma VM ou um cluster Kubernetes, aceita variáveis de ambiente, health checks, resource principal e VNIC com IP público.

Esta exposição direta da porta 8501 é apropriada somente para uma demonstração controlada. Ela não oferece TLS nem autenticação na frente do Streamlit. Para uma publicação duradoura, coloque um OCI Load Balancer com HTTPS na frente do container, restrinja o NSG para aceitar 8501 apenas do load balancer e adicione autenticação à aplicação.

## Recursos e possíveis custos

Pare antes das etapas marcadas com **CRIA RECURSO** e confirme a criação no Console OCI.

| Etapa | Recurso ou consumo | Pode gerar custo |
|---|---|---|
| Criar repository e fazer push | OCIR e armazenamento das camadas | Sim, conforme armazenamento e transferência |
| Preparar rede | VCN, subnet, gateways, NSG e IP público | Pode haver cobrança associada a tráfego e serviços usados |
| Criar Container Instance | CPU, memória, armazenamento efêmero e rede | Sim, enquanto o recurso existir/executar |
| Consultar modelos OCI | OCI Generative AI on-demand | Sim, por uso do modelo |
| Logs, métricas e tráfego | Logging, Monitoring e saída de dados | Pode gerar custo conforme volume |
| Load Balancer futuro | Load Balancer público e certificado | Sim |

Consulte a página de preços e o Cost Estimator da sua conta antes de criar os recursos. Defina orçamento e alertas no compartment do projeto.

## 1. Informações necessárias

As informações públicas já conhecidas do OCIR estão versionadas em `deploy/ocir.env`:

```bash
source deploy/ocir.env
```

Isso configura `OCIR_REGISTRY=gru.ocir.io`, `OCIR_NAMESPACE=grbqyonohluq` e
`OCIR_REPOSITORY=mdo-logistics-ai`. O arquivo não deve receber Auth Tokens,
senhas, OCIDs, chaves ou qualquer outro segredo.

Obtenha no Console OCI, sem gravar os valores sensíveis no Git:

- `<OCI_REGION>`: identificador canônico, por exemplo o formato `xx-example-1`;
- `<OCI_COMPARTMENT_OCID>` e `<OCI_COMPARTMENT_NAME>`;
- `<OCI_USERNAME>` e, se aplicável, `<OCI_IDENTITY_DOMAIN>`;
- um Auth Token do usuário para o login do Docker;
- `<OCI_AVAILABILITY_DOMAIN>`;
- `<OCI_VCN_OCID>`, `<OCI_SUBNET_OCID>` e `<OCI_NSG_OCID>`;
- `<OCI_CONTAINER_DYNAMIC_GROUP>`;
- `OCI_GENERATION_MODEL_ID` e `OCI_EMBEDDING_MODEL_ID` disponíveis na região;
- o compartment que autoriza as inferências do OCI Generative AI.

Use tags como `project=mdo-logistics-ai` nos recursos para facilitar inventário e remoção posterior.

## 2. Pré-validação local

```bash
git status --short
pytest
docker build -t mdo-logistics-ai:latest .
docker run --rm -p 8501:8501 mdo-logistics-ai:latest
```

Em outro terminal:

```bash
curl --fail http://127.0.0.1:8501/_stcore/health
```

O resultado esperado do health check é `ok`.

## 3. Autenticar o OCI CLI

O caminho mais simples é usar o **OCI Cloud Shell**, que já vem autenticado. Para usar a CLI localmente, configure o perfil fora do repositório:

```bash
oci setup config
oci iam region-subscription list \
  --query 'data[].{region:"region-name",status:status}' \
  --output table
```

O `oci setup config` cria configuração e chave no diretório pessoal do usuário. Nunca copie esses arquivos para o projeto ou para a imagem Docker.

Confirme a região ativa:

```bash
oci iam region-subscription list \
  --query 'data[?status==`READY`]."region-name"' \
  --output table
```

Nos comandos seguintes, substitua literalmente todos os placeholders `<...>`.

## 4. Policies do operador de deploy

Peça ao administrador para conceder apenas o necessário ao grupo que fará o deploy. Um ponto de partida é:

```text
Allow group <OCI_DEPLOY_GROUP> to inspect repos in compartment <OCI_COMPARTMENT_NAME>
Allow group <OCI_DEPLOY_GROUP> to manage repos in compartment <OCI_COMPARTMENT_NAME> where ANY {request.permission='REPOSITORY_CREATE', request.permission='REPOSITORY_READ', request.permission='REPOSITORY_UPDATE'}
Allow group <OCI_DEPLOY_GROUP> to read objectstorage-namespaces in tenancy
Allow group <OCI_DEPLOY_GROUP> to manage compute-container-family in compartment <OCI_COMPARTMENT_NAME>
Allow group <OCI_DEPLOY_GROUP> to use virtual-network-family in compartment <OCI_COMPARTMENT_NAME>
```

Se a rede for administrada por outra equipe, retire a permissão de rede do grupo de deploy e peça ao administrador somente os OCIDs da subnet e do NSG já preparados.

## 5. Criar ou selecionar o repository no OCIR

Obtenha o namespace:

```bash
oci os ns get --query data --raw-output --region <OCI_REGION>
```

Liste repositories existentes antes de criar outro:

```bash
oci artifacts container repository list \
  --compartment-id <OCI_COMPARTMENT_OCID> \
  --display-name "$OCIR_REPOSITORY" \
  --region <OCI_REGION> \
  --all
```

**CRIA RECURSO — OCIR:** o comando abaixo cria um repository privado. Confirme o compartment e a política de custos antes de executá-lo. Pule se o repository já existir.

```bash
oci artifacts container repository create \
  --compartment-id <OCI_COMPARTMENT_OCID> \
  --display-name "$OCIR_REPOSITORY" \
  --is-public false \
  --region <OCI_REGION>
```

## 6. Login, tag e push

No Console, abra o perfil do usuário → **Tokens and keys** → **Auth tokens** e gere um Auth Token para o Docker. Copie-o para um gerenciador seguro: ele não volta a ser exibido.

O login abaixo solicita o token interativamente como senha, evitando registrá-lo no histórico do shell:

```bash
docker login "$OCIR_REGISTRY" \
  --username "${OCIR_NAMESPACE}/<OCI_USERNAME>"
```

Para usuário federado, use:

```bash
docker login "$OCIR_REGISTRY" \
  --username "${OCIR_NAMESPACE}/<OCI_IDENTITY_DOMAIN>/<OCI_USERNAME>"
```

Não use o token diretamente em `--password`. O Docker poderá armazenar a credencial em sua configuração local; prefira um credential helper e faça `docker logout` ao terminar.

Use uma tag imutável, como o commit atual:

```bash
docker build -t mdo-logistics-ai:latest .
docker tag mdo-logistics-ai:latest \
  "${OCIR_REGISTRY}/${OCIR_NAMESPACE}/${OCIR_REPOSITORY}:<IMAGE_TAG>"
```

**ARMAZENA DADOS NO OCIR:** o push envia camadas ao repository e passa a consumir armazenamento/transferência conforme a política de preços.

```bash
docker push \
  "${OCIR_REGISTRY}/${OCIR_NAMESPACE}/${OCIR_REPOSITORY}:<IMAGE_TAG>"
```

Valide a imagem publicada:

```bash
oci artifacts container image list \
  --compartment-id <OCI_COMPARTMENT_OCID> \
  --repository-name "$OCIR_REPOSITORY" \
  --region <OCI_REGION> \
  --all
```

## 7. Rede pública para a demonstração

Reutilize uma VCN apropriada, se houver. Caso precise criar rede, confirme antes todos os recursos: VCN, Internet Gateway, Service Gateway, route table, subnet pública e NSG.

Configuração mínima:

1. subnet pública capaz de atribuir IPv4 público;
2. Internet Gateway associado à VCN;
3. route rule `0.0.0.0/0 → Internet Gateway`;
4. Service Gateway para acesso privado aos serviços Oracle da região, necessário para o pull do OCIR conforme a documentação de Container Instances;
5. regra de rota para **All `<OCI_REGION>` Services in Oracle Services Network → Service Gateway**;
6. NSG associado à VNIC do Container Instance;
7. ingresso stateful TCP, source `0.0.0.0/0`, destination port `8501`;
8. egresso TCP 443 para os endpoints OCI/OCIR e demais destinos requeridos pela aplicação.

Abrir `0.0.0.0/0:8501` torna a interface acessível por qualquer endereço da internet. Para uma demonstração restrita, substitua `0.0.0.0/0` pelo CIDR do avaliador ou da sua rede.

## 8. Dynamic group e IAM do container

Crie um dynamic group limitado ao compartment das Container Instances:

```text
ALL {resource.type='computecontainerinstance', resource.compartment.id='<OCI_CONTAINER_INSTANCE_COMPARTMENT_OCID>'}
```

Permita que o resource principal puxe somente imagens do compartment do OCIR:

```text
Allow dynamic-group <OCI_CONTAINER_DYNAMIC_GROUP> to read repos in compartment <OCI_REGISTRY_COMPARTMENT_NAME>
```

Se a aplicação usar OCI Generative AI, adicione somente as duas operações de inferência utilizadas pelo código:

```text
Allow dynamic-group <OCI_CONTAINER_DYNAMIC_GROUP> to use generative-ai-chat in compartment <OCI_GENERATIVE_AI_COMPARTMENT_NAME>
Allow dynamic-group <OCI_CONTAINER_DYNAMIC_GROUP> to use generative-ai-text-embedding in compartment <OCI_GENERATIVE_AI_COMPARTMENT_NAME>
```

Não é necessário conceder `manage generative-ai-family`. Alterações de dynamic group e policy podem levar alguns minutos para propagar.

## 9. Variáveis da aplicação

### Produção com OCI Generative AI

Configure como variáveis do container; nenhum dos valores abaixo é uma chave privada:

```dotenv
EMBEDDING_PROVIDER=oci
GENERATION_PROVIDER=oci
OCI_AUTH_TYPE=resource_principal
OCI_REGION=<OCI_REGION>
OCI_COMPARTMENT_ID=<OCI_GENERATIVE_AI_COMPARTMENT_OCID>
OCI_GENERATION_MODEL_ID=<OCI_GENERATION_MODEL_ID>
OCI_EMBEDDING_MODEL_ID=<OCI_EMBEDDING_MODEL_ID>
CHUNK_SIZE=1000
CHUNK_OVERLAP=150
TOP_K=4
MINIMUM_RELEVANCE=0.12
```

No OCI Container Instances, mantenha **Resource principal enabled**. O SDK obtém credenciais temporárias do ambiente OCI; não monte `~/.oci`, fingerprint ou private key.

### Demonstração com fallback local

Para validar o deploy antes de habilitar o Generative AI:

```dotenv
EMBEDDING_PROVIDER=local
GENERATION_PROVIDER=local
LOCAL_EMBEDDING_DIMENSION=512
CHUNK_SIZE=1000
CHUNK_OVERLAP=150
TOP_K=4
MINIMUM_RELEVANCE=0.12
```

Com providers `auto`, a aplicação usa OCI individualmente quando região, compartment e o model ID correspondente estão preenchidos; caso contrário, usa o provider local. Com providers explicitamente `oci`, configuração incompleta causa erro claro na inicialização.

## 10. Criar a OCI Container Instance

**CRIA RECURSO COMPUTACIONAL PAGO:** esta etapa cria CPU/memória/rede executando continuamente até que o recurso seja parado ou excluído. Confirme shape, preço e orçamento antes de selecionar **Create**.

No Console OCI:

1. acesse **Developer Services → Container Instances → Create container instance**;
2. escolha `<OCI_COMPARTMENT_NAME>` e `<OCI_AVAILABILITY_DOMAIN>`;
3. para uma demonstração inicial, avalie `CI.Standard.E4.Flex`, 1 OCPU e 2 GB; confirme disponibilidade e preço da sua região;
4. selecione a VCN, a subnet pública e **Assign a public IPv4 address**;
5. associe `<OCI_NSG_OCID>`;
6. mantenha restart policy **Always**;
7. selecione a imagem privada `gru.ocir.io/grbqyonohluq/mdo-logistics-ai:<IMAGE_TAG>`;
8. mantenha **Resource principal enabled**;
9. marque a verificação de usuário não-root; a imagem executa como UID `10001`;
10. adicione as variáveis da seção anterior;
11. não altere o `CMD` da imagem: ele já escuta `0.0.0.0:8501` em modo headless;
12. adicione health check HTTP na porta `8501`, path `/_stcore/health`, delay inicial `30s`, intervalo `30s`, timeout `5s` e threshold de falha `3`;
13. revise todos os dados e só então selecione **Create**.

Para preparar um deploy por CLI sem adivinhar o schema JSON da sua versão instalada:

```bash
oci container-instances container-instance create \
  --generate-param-json-input containers > containers.json
oci container-instances container-instance create \
  --generate-param-json-input shape-config > shape-config.json
oci container-instances container-instance create \
  --generate-param-json-input vnics > vnics.json
```

Preencha os três arquivos localmente, não os adicione ao Git, confira o diff visualmente e então use:

```bash
oci container-instances container-instance create \
  --availability-domain <OCI_AVAILABILITY_DOMAIN> \
  --compartment-id <OCI_COMPARTMENT_OCID> \
  --display-name mdo-logistics-ai \
  --shape <OCI_CONTAINER_INSTANCE_SHAPE> \
  --shape-config file://shape-config.json \
  --containers file://containers.json \
  --vnics file://vnics.json \
  --container-restart-policy ALWAYS \
  --wait-for-state SUCCEEDED \
  --region <OCI_REGION>
```

O comando acima cria recurso pago e não deve ser executado até que os JSONs e o custo tenham sido aprovados.

## 11. Validar o endpoint público

No detalhe da Container Instance, copie o VNIC OCID e o public IP. Pela CLI:

```bash
oci network vnic get \
  --vnic-id <OCI_VNIC_OCID> \
  --query 'data."public-ip"' \
  --raw-output
```

Valide:

```bash
curl --fail http://<PUBLIC_IP>:8501/_stcore/health
```

Abra `http://<PUBLIC_IP>:8501`, teste uma pergunta documental e outra ausente. Depois registre a URL no README e capture as evidências.

## 12. Evidências da entrega

Adicione manualmente, sem dados pessoais, tokens ou OCIDs visíveis:

- `screenshots/01-interface-local.png` — interface funcionando localmente;
- `screenshots/02-resposta-documental.png` — resposta fundamentada e fontes;
- `screenshots/03-resposta-sem-informacao.png` — recusa para pergunta fora da base;
- `screenshots/04-oci-container.png` — Container Instance em execução, com identificadores sensíveis ocultos;
- `screenshots/05-aplicacao-publica.png` — aplicação aberta pelo endpoint público.

## 13. Encerrar e controlar custos

Depois da avaliação:

1. pare ou exclua a Container Instance;
2. remova imagens antigas do OCIR que não precisam ser mantidas;
3. preserve ou remova rede, policies e dynamic group conforme o uso compartilhado;
4. revogue o Auth Token de push se ele foi criado apenas para este deploy;
5. confira Cost Analysis, orçamento e logs de auditoria.

Não exclua VCN, subnet, gateway, NSG, policy ou repository sem confirmar que não são compartilhados por outros projetos.

## Referências oficiais

- [OCI Container Instances](https://docs.oracle.com/en-us/iaas/Content/container-instances/overview-of-container-instances.htm)
- [Criar uma Container Instance](https://docs.oracle.com/en-us/iaas/Content/container-instances/creating-a-container-instance.htm)
- [IAM de Container Instances](https://docs.oracle.com/en-us/iaas/Content/container-instances/permissions/policy-reference.htm)
- [Criar repository no OCIR](https://docs.oracle.com/en-us/iaas/Content/Registry/Tasks/registrycreatingarepository.htm)
- [Push com Docker no OCIR](https://docs.oracle.com/en-us/iaas/Content/Registry/Tasks/registrypushingimagesusingthedockercli.htm)
- [IAM do OCI Generative AI](https://docs.oracle.com/en-us/iaas/Content/generative-ai/model-permissions.htm)
- [Internet Gateway e rede pública](https://docs.oracle.com/en-us/iaas/Content/Network/Tasks/managingIGs.htm)
