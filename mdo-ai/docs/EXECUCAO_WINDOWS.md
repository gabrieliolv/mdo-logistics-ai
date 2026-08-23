# Executando o MDO Logistics AI no Windows

Este guia usa o **CMD (Command Prompt)** no Windows 10 ou 11. O projeto precisa de Python 3.11 ou superior, Git e conexão com a internet somente na instalação inicial das dependências.

## 1. Verificar os pré-requisitos

Abra o CMD e execute:

```cmd
py --version
git --version
```

Quando houver mais de uma versão de Python instalada, confirme a 3.11:

```cmd
py -3.11 --version
```

## 2. Clonar e abrir a pasta correta

```cmd
git clone <URL_DO_REPOSITORIO>
cd mdo-logistics-ai\mdo-ai
```

Neste repositório, a aplicação está na subpasta `mdo-ai`; por isso o segundo comando entra nela antes de executar os comandos do projeto.

## 3. Criar e ativar o ambiente virtual

```cmd
py -3.11 -m venv .venv
.venv\Scripts\activate
```

Quando a ativação terminar, `(.venv)` deve aparecer no início da linha do CMD.

Atualize o pip e instale as dependências de execução:

```cmd
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

`requirements-dev.txt` é necessário somente para desenvolvimento e testes:

```cmd
python -m pip install -r requirements-dev.txt
```

## 4. Testar o RAG no terminal

O script usa os mesmos serviços da interface e cria ou reaproveita o índice FAISS:

```cmd
python scripts\test_rag.py "O que significa D+1?"
python scripts\test_rag.py "Qual o prazo normal para AR externo?"
python scripts\test_rag.py "O que acontece se não houver bloco em estoque?"
python scripts\test_rag.py "Onde consulto se o pedido está pronto?"
python scripts\test_rag.py "Qual é o valor do frete para Uberaba?"
```

Exemplo de resposta esperada para D+1:

```text
Pergunta:
O que significa D+1?

Resposta:
Próximo dia útil.

Fontes:
- faq_cenarios.pdf
- guia_logistica.pdf
```

Para a pergunta sobre frete para Uberaba, o agente deve informar que não encontrou respaldo na documentação, sem inventar um valor.

Os PDFs que formam a base de conhecimento são `data/guia_logistica.pdf` e `data/faq_cenarios.pdf`.

## 5. Executar os testes automatizados

Com as dependências de desenvolvimento instaladas:

```cmd
python -m pytest -q
```

Esse comando valida extração, chunking, providers locais, recuperação, persistência FAISS e respostas fundamentadas.

## 6. Iniciar a interface Streamlit

Use o módulo Python para não depender do `PATH` do executável Streamlit:

```cmd
python -m streamlit run app\main.py
```

Abra `http://localhost:8501`. O health check está em `http://localhost:8501/_stcore/health` e deve responder `ok`.

## 7. Debug e cache

Para mostrar o contexto recuperado, documento, página e scores de relevância, antes de iniciar a aplicação execute:

```cmd
set SHOW_RAG_DEBUG=true
python -m streamlit run app\main.py
```

Para voltar ao modo limpo:

```cmd
set SHOW_RAG_DEBUG=false
```

O índice FAISS é reutilizado automaticamente. `CACHE_DIR` é opcional; no Windows, o projeto já escolhe um caminho compatível quando a pasta do projeto contém caracteres não ASCII. Para definir um local manualmente:

```cmd
set CACHE_DIR=C:\mdo-cache\vector_store
```

## Fluxo RAG

```text
PDF
↓
Extração de texto
↓
Chunking
↓
Embeddings
↓
FAISS
↓
Pergunta
↓
Busca semântica
↓
Contexto recuperado
↓
Agente
↓
Resposta + fontes
```
