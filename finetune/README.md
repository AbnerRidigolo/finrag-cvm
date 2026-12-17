# Fine-tuning de embeddings: dados de treino (FT-01, FT-02)

Esta pasta prepara os dados do estudo da seção 7 do design. **Nenhum modelo foi treinado e nenhuma pergunta foi gerada ainda**: a geração custa dinheiro e espera autorização. O plano está em [`PLANO.md`](PLANO.md).

## Como rodar

```bash
python -m finetune.baixar      # 53 PDFs públicos (CVM e fnet) em data/raw/finetune/corpus
python -m finetune.corpus      # corpus.jsonl (fora do git) e corpus_manifesto.json (versionado)
python -m finetune.perguntas --modelo claude-haiku-5-5 -n 2000 --max-cost 2 --estimar
python -m finetune.perguntas --modelo claude-haiku-5-5 -n 2000 --max-cost 2   # pago
python -m finetune.negativos --denso intfloat/multilingual-e5-base            # GPU recomendada
pytest finetune/tests          # sem rede e sem chave
```

O preço do modelo precisa estar em `LLM_PRICES`. Para incluir os documentos do IPE, rode `python -m finetune.corpus --ipe --max-ipe 300` com a prata acessível.

## O corpus atual

| | Documentos | Trechos | Descartados por quase cópia | Curtos demais para medir |
| :-- | --: | --: | --: | --: |
| Resoluções da CVM (sem a 175) | 29 | 3.671 | 49 | 32 |
| Regulamentos de FIDC, Fiagro e FII | 22 | 4.042 | 204 | 6 |
| **Total** | **51** | **7.713** | **253** | **38** |

Mais 1 trecho repetido. São 6.768 trechos no treino e 945 na validação, divididos por documento. **O IPE ainda não entrou**, porque a prata dele está no S3 local do compose, que só o integrador sobe. A leitura está pronta e testada com uma prata fictícia.

## Contaminação

O teste de interseção vazia, por nome e por hash, roda sobre o manifesto versionado, sem precisar dos PDFs. `benchmark.json` guarda só hashes dos 16 documentos.

**O hash exato sozinho não bastava.** Rebaixei as 13 partes da Resolução 175 e 36 dos 38 `chunk_id` conferidos não bateram, embora o texto seja o mesmo: o pypdf parte as palavras em lugares diferentes ("seme stralmente"). Por isso o hash ignora espaços, e há uma medida de quase cópia.

**Controle positivo.** Arquivos do benchmark com o nome trocado, checados sem título:

| Arquivo renomeado | Resultado | Contenção |
| :-- | :-- | --: |
| Resolução 175 original, de 2022 | recusado | 0,75 |
| Resolução 175 consolidada em arquivo único | recusado | 0,84 |
| Outra versão do regulamento do VQS | recusado | 0,94 |
| Anexo X, idêntico | recusado | 1,00 |
| Suplementos da Resolução 175 (não está no benchmark) | aceito pelo conteúdo | 0,01 |

Com o nome ou o título original, os Suplementos também são recusados, pelo termo "resolução 175".

**Uma correção depois de ver os dados.** A primeira medida acusou 214 trechos de resoluções, e a maioria era o rodapé da CVM (endereço e telefones), igual em toda norma. Blocos presentes em 8 ou mais dos 16 documentos deixaram de contar, e restaram 49. Os limites de 0,5 não mudaram, e o controle positivo foi refeito depois.

**Recusados:** os regulamentos do Next Core e do Golgota, que contêm 79% e 78% dos blocos conhecidos do Croma. São outros fundos, com o mesmo modelo de regulamento. A regra foi mantida.

## Ressalvas

- **O Croma FIDC tem cobertura parcial.** O PDF da v0.3 não está no repositório nem apareceu na busca do fnet. A impressão dele vem de 17 trechos gravados na baseline, e não há hash do documento inteiro. O nome "Croma" também é barrado. Com o PDF original, `python -m finetune.benchmark data/raw/finetune/benchmark` fecha a lacuna.
- **Os outros 15 foram rebaixados, e não são os arquivos originais.** Os trechos da v0.3 que existem de cada um foram reconhecidos neles (contenção de pelo menos 0,9 na soma por documento), mas o `sha256` dos bytes é o do arquivo rebaixado.
- **Os trechos ainda podem compartilhar frases com o benchmark.** Abaixo de 0,5 de contenção, o trecho fica. Regulamentos de FIDC repetem cláusulas, e zerar isso tiraria o próprio domínio.
- **O ajuste também pode aprender o formato.** As perguntas de treino citam o assunto, como as 43 do benchmark. Um ganho só nas 43 pode ser formato; o conjunto difícil, escrito à mão, é o contrapeso.
- **Pré-treino não é verificável.** A Resolução 175 é pública e pode estar nos dados dos modelos base. A checagem cobre só o que nós adicionamos.
- **Os negativos são conservadores.** Cláusulas quase iguais (80%) saem, mesmo quando só um número muda entre dois fundos, que seria um negativo valioso. Em documento sem artigos, o documento inteiro sai. Uma amostra das triplas deve ser lida à mão antes do treino.

A mineração foi ensaiada no corpus real com 200 pseudo-perguntas montadas do próprio texto, sem LLM: nenhum negativo violou as regras, com `hashing` e com o MiniLM. Isso testa o fluxo, e não a qualidade dos negativos. O MiniLM levou 8 minutos em CPU, e o e5-base é maior.

## Pedidos ao integrador

1. `pyproject.toml`: `testpaths = ["tests", "finetune/tests"]`. Sem isso, **o CI não roda o teste de FT-01**.
2. `Makefile` e CI: incluir `finetune` no `ruff check` e no `ruff format --check`.
3. Com o compose no ar: `python -m finetune.corpus --ipe` e versionar o novo manifesto.
4. Decidir a rodada paga: 2.000 perguntas com `claude-haiku-5-5` têm custo esperado de US$ 0,22 a US$ 0,10 e US$ 0,50 por milhão de tokens.
