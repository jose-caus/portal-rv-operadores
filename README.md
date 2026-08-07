# Portal de Remuneração Variável dos Operadores

Aplicação em Streamlit para consulta individual da remuneração variável dos operadores.

Os dados são lidos da aba `BOT OPERADOR` do Google Sheets e podem ser atualizados manualmente pelo colaborador. O portal permite confirmar os valores por dia, registrar divergências e acompanhar a resposta da administração.

## Executar no Windows

Dê dois cliques em `iniciar_portal.bat` ou execute:

```powershell
pip install -r requirements.txt
$env:PORTAL_ADMIN_PASSWORD="defina-uma-senha-forte"
streamlit run app.py
```

## Publicação no Streamlit Community Cloud

Configure o segredo abaixo nas configurações do aplicativo:

```toml
PORTAL_ADMIN_PASSWORD = "defina-uma-senha-forte"
```

O arquivo `data/portal.db`, senhas, backups e arquivos temporários não devem ser enviados ao GitHub.

## Limitação do piloto

O banco SQLite do plano de teste não oferece persistência garantida após reinicializações ou novas publicações. Para uso definitivo, migre confirmações, divergências e respostas para um banco gerenciado.
