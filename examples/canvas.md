# Modo canvas do tts-md

```canvas
flowchart LR
  subgraph front[Front-end]
    web["`**Web app**
    Renderiza a tela e chama a API com `fetch`.`"]
    mobile["`**App**
    iOS e Android.`"]
  end
  subgraph back[Back-end]
    api["`**API Gateway**
    Autentica, aplica **rate limit** e roteia.`"]
    api@{ eyebrow: "V2 · GATEWAY", badge: manual }
    subgraph dados[Dados]
      db[("`**Postgres**
      Guarda `Credit` e `CreditExpend`.`")]
      cache["`**Redis**
      Cache de sessão.`"]:::warning
    end
  end
  web -->|HTTPS| api
  mobile --> api
  api -->|SQL| db
  api -.-> cache
```

Este é o mapa inteiro do sistema: o front-end à esquerda e o back-end à direita.
Tudo começa no navegador !{@web}, onde o web app chama a API.
O aplicativo móvel !{@mobile} faz a mesma coisa, pelo mesmo caminho.
As duas chamadas chegam ao gateway !{@api}, que autentica e aplica o limite de requisições !{*api|3s}.
Dali, os dados vão para a área de dados !{@back/dados}, com o Postgres !{db@50%,40%} e o cache em Redis.

## Antes e depois

Agora uma comparação de telas ![[images/antes.png]] ![[images/depois.png]], a antiga à esquerda e a nova à direita.
Na versão nova, o botão !{images/depois.png@300,280} ficou maior e verde.

```python
def total(itens):
    soma = 0
    for item in itens:
        soma += item.preco
    return soma
```

O cálculo do total começa aqui !{L1} e soma o preço de cada item !{L3-4}.

Para fechar, voltamos para a visão geral do sistema !{clear}.
