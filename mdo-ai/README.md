# MDO Logistics AI

Agente inteligente para consulta de logística, prazos e rastreamento de pedidos do Mercadão dos Óculos. O projeto foi desenvolvido para o Challenge Alura Agente e está preparado para uma implantação posterior na Oracle Cloud Infrastructure (OCI).

## Projeto

O MDO Logistics AI responde perguntas operacionais sobre prazos de fabricação, regras de D+1, disponibilidade de matéria-prima, rotas, transporte entre unidades e canais de consulta de status. Toda resposta é fundamentada nos PDFs em `data/`; quando não há evidência suficiente, o agente informa que não encontrou a informação em vez de criar uma resposta.

## Problema

As informações sobre prazos e logística estão distribuídas em documentação operacional. Essa dispersão pode causar dúvidas no atendimento, confusão entre prazo de fabricação e prazo total e respostas inconsistentes sobre rotas, urgências e rastreamento.

## Solução

A aplicação implementa RAG (Retrieval-Augmented Generation): extrai e normaliza o texto dos PDFs, divide cada página em trechos sobrepostos, gera embeddings, indexa os vetores no FAISS e recupera somente o contexto mais relevante para cada pergunta. O agente recebe a pergunta e esses trechos — nunca os PDFs completos — e exibe também o documento e a página usados como fonte.

O provider `auto` prioriza OCI Generative AI quando todas as variáveis necessárias estão configuradas. Sem credenciais OCI, a aplicação usa embeddings locais por hashing e geração extrativa. Esse fallback é determinístico, não baixa modelos adicionais e permite executar a demonstração e os testes offline; para produção, configure os modelos OCI.

## Arquitetura

```mermaid
flowchart TD
    A[Documentos PDF] --> B[Extração e normalização]
    B --> C[Chunking com sobreposição]
    C --> D[Embeddings OCI ou locais]
    D --> E[Índice FAISS em cache]
    F[Pergunta do usuário] --> G[Embedding da pergunta]
    G --> E
    E --> H[Top K trechos relevantes]
    H --> I[Agente OCI ou extrativo]
    F --> I
    I --> J[Resposta e fontes]
```

O índice usa similaridade de cosseno e é persistido em `.cache/vector_store`. Seu fingerprint inclui os PDFs, os parâmetros de chunking e o provider de embeddings; assim, ele só é recalculado quando a base ou a configuração relevante muda. O Streamlit também mantém o runtime em cache durante a execução.

## Tecnologias

- Python 3.11+
- Streamlit
- PyPDF
- NumPy
- FAISS
- OCI Python SDK e OCI Generative AI
- python-dotenv
- Pytest
- Docker

## Estrutura do projeto

```text
mdo-logistics-ai/
├── app/
│   ├── main.py
│   ├── services/
│   │   ├── agent.py
│   │   ├── document_processor.py
│   │   ├── embeddings.py
│   │   ├── retriever.py
│   │   └── vector_store.py
│   └── utils/
│       └── config.py
├── data/
│   ├── faq_cenarios.pdf
│   └── guia_logistica.pdf
├── docs/
│   └── OCI_DEPLOY.md
├── deploy/
│   └── ocir.env
├── screenshots/
│   └── .gitkeep
├── tests/
│   ├── test_agent.py
│   ├── test_document_processor.py
│   └── test_retriever.py
├── .dockerignore
├── .env.example
├── .gitignore
├── Dockerfile
├── LICENSE
├── pytest.ini
├── requirements-dev.txt
├── requirements.txt
└── README.md
```

## Como executar

Clone o repositório e crie um ambiente virtual:

```bash
git clone <URL-DO-REPOSITORIO>
cd mdo-logistics-ai
python -m venv .venv
```

No Windows:

```powershell
.venv\Scripts\activate
```

No Linux ou macOS:

```bash
source .venv/bin/activate
```

Instale as dependências, copie a configuração de exemplo e inicie a interface:

```bash
pip install -r requirements.txt
cp .env.example .env
streamlit run app/main.py
```

No Windows, copie `.env.example` para `.env` pelo Explorador ou use `copy .env.example .env`. Acesse `http://localhost:8501`. O arquivo `.env` pode permanecer com os campos OCI vazios para usar o modo local.

## Testando o agente localmente

O RAG funciona sem credenciais OCI, chaves de API, internet ou container. Com `EMBEDDING_PROVIDER=auto` e `GENERATION_PROVIDER=auto` (os valores padrão), a ausência da configuração OCI seleciona automaticamente embeddings locais por hashing e geração extrativa fundamentada nos PDFs.

Na pasta do projeto, execute:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app/main.py
```

No Windows, ative o ambiente com:

```powershell
.venv\Scripts\activate
```

Abra [http://localhost:8501](http://localhost:8501). O índice FAISS é criado na primeira inicialização e reutilizado em `.cache/vector_store` nas perguntas seguintes. Para conferir o servidor, abra `http://localhost:8501/_stcore/health`; a resposta esperada é `ok`.

Para visualizar os chunks, documento, página e score de similaridade que sustentam cada resposta, configure antes de iniciar:

```dotenv
SHOW_RAG_DEBUG=true
```

Sem essa variável, os detalhes permanecem recolhidos em **Ver contexto recuperado** e a interface não exibe scores.

`CACHE_DIR` é opcional. Se ficar vazio, Linux e Docker usam `.cache/vector_store` no projeto. No Windows, quando esse caminho tiver caracteres não ASCII, a aplicação usa um diretório compatível em `LOCALAPPDATA`/`TEMP` (ou o fallback público ASCII). Para escolher o local manualmente, use por exemplo `CACHE_DIR=C:\mdo-cache\vector_store`.

Também é possível testar o mesmo pipeline sem Streamlit:

```bash
python scripts/test_rag.py "O que significa D+1?"
python scripts/test_rag.py --debug "Qual o prazo normal para AR externo?"
```

## Executando localmente no Windows

Use o CMD e o Python Launcher para evitar dependência de configurações do `PATH`:

```cmd
git clone <URL_DO_REPOSITORIO>
cd mdo-logistics-ai\mdo-ai
py -3.11 -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

O guia completo, incluindo pré-requisitos, cache, debug e solução de problemas, está em [docs/EXECUCAO_WINDOWS.md](docs/EXECUCAO_WINDOWS.md).

## Testando o RAG pelo terminal

```cmd
python scripts\test_rag.py "O que significa D+1?"
python scripts\test_rag.py "Qual o prazo normal para AR externo?"
python scripts\test_rag.py "O que acontece se não houver bloco em estoque?"
python scripts\test_rag.py "Onde consulto se o pedido está pronto?"
python scripts\test_rag.py "Qual é o valor do frete para Uberaba?"
```

A última pergunta deve retornar que a informação não foi encontrada na documentação. Para executar a suíte automatizada, instale `requirements-dev.txt` e use `python -m pytest -q`.

## Executando com Streamlit

Com o ambiente virtual ativo, execute:

```cmd
python -m streamlit run app\main.py
```

Abra `http://localhost:8501`. Para depuração visual do RAG no CMD:

```cmd
set SHOW_RAG_DEBUG=true
python -m streamlit run app\main.py
```

## Publicação no Streamlit Community Cloud

O projeto é compatível com o fallback local: não requer credenciais OCI, caminhos absolutos locais ou um índice pré-existente. Os PDFs versionados em `data/` são carregados usando caminhos relativos ao projeto e o índice FAISS pode ser reconstruído após uma reinicialização.

Como a aplicação está na subpasta `mdo-ai` deste repositório, selecione `mdo-ai/app/main.py` como **Main file path** na tela de criação do app. O `requirements.txt` na mesma subpasta é reconhecido pelo Community Cloud. Se `mdo-ai` for publicado como raiz de um repositório separado, o entrypoint passa a ser `app/main.py`.

No Streamlit Community Cloud, conecte o GitHub, escolha repositório e branch, informe esse caminho e faça o deploy. Não inclua `.env` ou credenciais OCI; o modo `auto` usará o provider local na ausência dessa configuração. Consulte a documentação oficial sobre [arquivos em subpastas](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/file-organization) e [dependências](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/app-dependencies).

Perguntas de validação manual:

- `O que significa D+1?` — próximo dia útil.
- `Qual o prazo normal para AR externo?` — 10 a 12 dias úteis.
- `O que acontece se não houver bloco em estoque?` — acrescentar 3 dias úteis quando for preciso solicitar o bloco.
- `Onde consulto se o pedido está pronto?` — DILAB.
- `Se um pedido chegar ao escritório na sexta-feira, quando será conferido?` — segunda-feira, sem feriado.
- `Qual é o valor do frete para Uberaba?` — a aplicação deve responder que não encontrou essa informação na documentação.

## Configuração OCI

Não coloque OCIDs, chaves privadas ou outros segredos no código. Preencha no `.env`:

```dotenv
EMBEDDING_PROVIDER=auto
GENERATION_PROVIDER=auto
OCI_REGION=sa-saopaulo-1
OCI_COMPARTMENT_ID=<ocid-do-compartment>
OCI_EMBEDDING_MODEL_ID=<id-ou-ocid-do-modelo-de-embedding>
OCI_GENERATION_MODEL_ID=<id-ou-ocid-do-modelo-de-chat>
OCI_AUTH_TYPE=config_file
OCI_CONFIG_FILE=~/.oci/config
OCI_CONFIG_PROFILE=DEFAULT
```

Autenticação disponível:

- `config_file`: desenvolvimento local com o arquivo padrão do OCI CLI;
- `instance_principal`: execução em um recurso OCI com Dynamic Group e policy adequados.

Em produção, recomenda-se `EMBEDDING_PROVIDER=oci` e `GENERATION_PROVIDER=oci` para falhar de forma explícita caso a configuração OCI esteja incompleta. A aplicação usa serving mode on-demand e suporta chat Cohere ou modelos no formato genérico do OCI SDK.

Parâmetros centralizados do RAG:

```dotenv
CHUNK_SIZE=1000
CHUNK_OVERLAP=150
TOP_K=4
MINIMUM_RELEVANCE=0.12
```

`CHUNK_SIZE` e `CHUNK_OVERLAP` são medidos em caracteres. Se for usado o modelo OCI Cohere Embed 3, os textos são enviados em lotes de até 96 e truncados no fim quando necessário.

## Exemplos de perguntas

- Qual o prazo para AR externo?
- O que significa D+1?
- O que acontece se não houver bloco em estoque?
- Onde consulto se o pedido está pronto?
- Como funciona o envio de Ituiutaba?
- O que acontece quando um pedido perde uma rota?

## Exemplos de respostas

**O que significa D+1?**  
Próximo dia útil.

**Onde consulto se o pedido está pronto?**  
Consulte o DILAB. Nesta versão, o agente não acessa o sistema diretamente.

**O que acontece se não houver bloco em estoque?**  
É necessário solicitar o bloco e acrescentar 3 dias úteis ao prazo, conforme a regra documentada.

**Qual é o valor do frete para Uberaba?**  
Não encontrei essa informação na documentação disponível.

## Testes

Os testes não realizam chamadas externas: providers e respostas são mockados ou usam o fallback local.

```bash
pytest
```

## Docker

Crie a imagem:

```bash
docker build -t mdo-logistics-ai .
```

Execute em modo local:

```bash
docker run --rm -p 8501:8501 mdo-logistics-ai
```

Ou passe a configuração OCI:

```bash
docker run --rm -p 8501:8501 --env-file .env \
  -v "$HOME/.oci:/home/appuser/.oci:ro" \
  mdo-logistics-ai
```

Em OCI Container Instances, não monte o diretório local: use resource principal conforme o guia de deploy. `instance_principal` permanece disponível para uma eventual execução em OCI Compute VM.

## Deploy OCI

O projeto está preparado para ser empacotado e publicado posteriormente na Oracle Cloud Infrastructure. O passo a passo completo, incluindo OCIR, Container Instances, rede, IAM, custos e validação, está em [docs/OCI_DEPLOY.md](docs/OCI_DEPLOY.md).

Os identificadores públicos já conhecidos do OCIR estão em `deploy/ocir.env`. Carregue-os antes dos comandos de login, tag e push:

```bash
source deploy/ocir.env
```

Esta entrega não cria Container Registry, Container Instance, rede, policies ou qualquer recurso que possa gerar custos.

Etapas pendentes para o deploy:

1. escolher a região e confirmar a disponibilidade dos modelos OCI;
2. criar ou selecionar os modelos de embedding e geração;
3. configurar autenticação, Dynamic Group e policies de menor privilégio;
4. publicar a imagem no OCI Container Registry;
5. executar a imagem em um serviço com acesso ao Generative AI e porta 8501;
6. validar logs, health check e comportamento público antes da divulgação.

Aplicação em produção:  
`[ADICIONAR URL APÓS DEPLOY]`

Evidência:  
`screenshots/05-aplicacao-publica.png`

Evidências previstas:

- `screenshots/01-interface-local.png`
- `screenshots/02-resposta-documental.png`
- `screenshots/03-resposta-sem-informacao.png`
- `screenshots/04-oci-container.png`
- `screenshots/05-aplicacao-publica.png`

## Limitações

- O agente não possui acesso direto ao DILAB.
- O agente não possui acesso ao grupo de WhatsApp.
- O status atual do pedido não pode ser consultado automaticamente.
- A disponibilidade de bloco depende de confirmação do laboratório.
- As respostas são limitadas à documentação em `data/`.
- O fallback local é lexical/extrativo e menos semântico que os modelos OCI.
- A documentação não define de forma suficiente se o dia de entrada no laboratório conta como primeiro dia de fabricação.

## Melhorias futuras

- integração segura com o DILAB;
- integração com uma fonte estruturada de pedidos e com o canal de envios;
- histórico de conversas e feedback de respostas;
- autenticação e controle de acesso;
- observabilidade e avaliação contínua do RAG;
- banco vetorial gerenciado na OCI;
- OCR para documentos digitalizados sem camada de texto.

## Segurança

O `.gitignore` exclui `.env`, caches, ambientes virtuais e extensões comuns de chaves. O `.dockerignore` impede que segredos locais sejam copiados para a imagem. Revise sempre o diff antes de commits e nunca publique o arquivo de configuração OCI nem chaves privadas.

## Licença

Distribuído sob a licença MIT. Consulte [LICENSE](LICENSE).
