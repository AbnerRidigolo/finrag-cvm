# 0005 · S3 local com SeaweedFS, no lugar do MinIO

## Status

Aceito (2026-12-15), aprovado pelo Abner na revisão do plano da onda 2 (decisão D1 do plano da Fase 2). Substitui a menção ao MinIO no [ADR 0002](0002-local-primeiro-open-source.md), no DAT-04, no INF-01 e no design.

## Contexto

O design previa o MinIO como S3 local para o bronze e a prata (DAT-04). Ao verificar as fontes antes de planejar a Fase 2, em 2026-12-15:
- o repositório da edição comunitária do MinIO está arquivado, somente leitura, desde abril de 2026;
- as imagens `minio/minio` saíram do Docker Hub em setembro de 2026. `docker manifest inspect minio/minio:latest` falha, e o `quay.io` passou a exigir conta;
- o cliente `minio` do PyPI não tem versão desde novembro de 2025.

Um projeto que precisa subir com `docker compose` na máquina de quem avalia não pode depender de uma imagem que não baixa.

## Decisão

- **Servidor:** SeaweedFS (`chrislusf/seaweedfs:4.58`, Apache-2.0, ativo desde 2015). O modo `weed mini` roda master, volume, filer e o gateway S3 num contêiner só, e cria os buckets `finrag-bronze` e `finrag-prata` na subida (`-bucket=`). Não precisa de serviço de inicialização.
- **Cliente:** `boto3`, com endereçamento por caminho (`addressing_style: path`), atrás do protocolo `ObjectStore` de `data_platform/common/storage.py`. O dbt lê a prata pelo `httpfs` do DuckDB, com um secret S3 no `profiles.yml`.
- **Testes:** usam `LocalObjectStore`, que grava em disco. Nenhum teste fala com o S3.

## Alternativas consideradas

- **Fork do MinIO (`pgsty/silo`).** Mesmo código e mesma API, mas mantido por um grupo pequeno e recente. Fica como plano B: trocar é mudar a imagem.
- **RustFS (`rustfs/rustfs:1.0.7`).** Compatível com S3 e leve, mas a versão 1.0 é recente demais para servir de base.
- **Disco local sem S3.** Mais simples, mas tira da plataforma o que ela quer mostrar: o mesmo código rodando contra um object store, como rodaria em nuvem.

## Consequências

- Conferido de ponta a ponta contra o contêiner real: `bronze_put` grava; uma segunda gravação igual não muda nada; conteúdo diferente na mesma chave dá `BronzeConflict`; chave inexistente vira `FileNotFoundError`; credencial errada é recusada.
- O código só fala S3. Trocar de servidor, local ou em nuvem, é trocar o `S3_ENDPOINT_URL`.
- As credenciais do compose são de desenvolvimento, com as portas presas a `127.0.0.1`, e o `.env` as sobrescreve.
- **Ressalva:** o SeaweedFS não é o padrão de mercado que o MinIO era. Quem avalia pode não conhecê-lo. O README explica a troca em uma linha e aponta para este ADR.

## Requisitos

- `DAT-04`: bronze imutável em `s3://finrag-bronze/<fonte>/<data_ref>/`.
- `INF-01`: perfil `data` com o S3 local, o Postgres e o Airflow.
- `NFR-01`: o perfil `core` continua sem depender de nada disso.
