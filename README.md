# CribariRules

Revisor de manuscritos LaTeX. O app compara fontes `.tex`, bibliografia e o
PDF compilado com uma coleção de regras editoriais e devolve um parecer
estruturado regra por regra.

## Executar localmente

```bash
python -m venv .venv
pip install -r requirements.txt
streamlit run app.py
```

Configure a chave de uma destas formas:

1. Cole a chave na barra lateral durante a sessão; ou
2. Copie `.streamlit/secrets.toml.example` para `.streamlit/secrets.toml` e informe:

```toml
GEMINI_API_KEY = "sua_chave"
```

O modelo padrão é `gemini-3.5-flash-lite`. Para substituí-lo sem alterar o código,
defina a variável de ambiente `GEMINI_MODEL`.

## Arquivos aceitos

- Fonte obrigatória: `.tex`
- Documento compilado obrigatório: `.pdf`
- Bibliografia opcional: `.bib`

O PDF é enviado temporariamente à Files API do Gemini e removido quando a
análise termina. A chave da API não é exibida pelo app.
