# Extração jurídica com IA: leitura dupla + árbitro

Pipeline que lê autos de processos judiciais com LLM e extrai, para cada processo, risco de perda, valor estimado, honorários e pagamentos, com cada número amarrado a uma citação literal do documento.

> Versão de portfólio de um sistema desenvolvido para um escritório de advocacia. Todos os dados, nomes e números aqui são fictícios.

## O problema

Todo fim de ano a auditoria de uma empresa pede ao escritório a posição de cada processo em aberto numa data-base: quanto a empresa pode perder, com que chance, o que já pagou e quais honorários deve. Com centenas de processos e milhares de documentos, a leitura manual leva semanas. Um LLM lê rápido, mas erra de um jeito perigoso: o erro vem escrito com a mesma confiança do acerto, e um valor trocado vai parar no balanço da empresa.

## A solução

O LLM faz a leitura pesada, e o código decide em que leitura se pode confiar.

- **Leitura dupla independente.** Dois leitores (A e B) leem o mesmo dossiê sem ver a leitura um do outro, com roteiros diferentes (o B é instruído a ser cético e começa por "quem é o réu?") e, se quiser, com provedores diferentes (OpenAI num, Anthropic no outro).
- **Árbitro só quando há divergência.** O código compara os campos críticos. Se A e B concordam, a leitura está pronta. Se discordam, um terceiro LLM recebe as duas leituras, a lista exata dos campos em conflito e os autos, e decide campo a campo, justificando com o ato e a data.
- **Validador com esquema e citações conferidas por programa.** Toda resposta é um JSON com esquema fixo. Cada campo crítico exige uma citação, e o validador confere se o trecho existe *literalmente* no documento citado e se o valor informado está escrito nele (ou sai de uma conta explícita, como `3000 x 4 = 12000`). Resposta recusada volta para o mesmo LLM com a lista de erros, até 3 tentativas.
- **Banco SQLite de estado.** Processos, documentos (com SHA-256), leituras e eventos. Tudo é idempotente: o pipeline pode parar e recomeçar sem refazer o que já foi validado nem gastar LLM à toa.
- **Portões de qualidade.** Nenhuma etapa começa se a anterior não passou no seu portão (detalhes abaixo).
- **Humano no circuito.** O sistema não "decide" o caso difícil: marca `conferir: true` (valor alto, cliente no polo ativo, contradição nos autos) e gera a lista de revisão humana.
- **Modo simulado.** Roda de ponta a ponta sem chave de API, com respostas gravadas, inclusive uma resposta que o validador recusa e o LLM corrige na segunda tentativa.

## Arquitetura

```mermaid
flowchart TD
    D[dados/processos<br/>capa, movimentações, documentos] --> I[init: SQLite com SHA-256]
    I --> P1{Portão 1<br/>coleta completa?}
    P1 -- não --> X[para e lista o que falta]
    P1 -- sim --> DOS[Dossiê por processo<br/>capa + movimentações + índice + íntegra]
    DOS --> A[Leitor A<br/>roteiro padrão]
    DOS --> B[Leitor B<br/>roteiro cético]
    A --> V1{Portão 2<br/>validador}
    B --> V2{Portão 2<br/>validador}
    V1 -- erros --> A
    V2 -- erros --> B
    V1 -- ok --> C{Portão 3<br/>A × B nos campos críticos}
    V2 -- ok --> C
    C -- concordam --> F[Leitura final]
    C -- divergem --> ARB[Árbitro<br/>2 leituras + campos em conflito + autos]
    ARB --> V3{Portão 2<br/>validador}
    V3 -- erros --> ARB
    V3 -- ok --> F
    F --> P4{Portão 4<br/>auditoria por regras}
    P4 --> R[relatorio.csv + totais por risco<br/>+ lista de revisão humana]
```

| Portão | O que confere | Feito por |
|---|---|---|
| 1. Coleta | Cada processo tem capa, movimentações e todo documento listado tem texto e SHA-256. Dossiê incompleto faria o LLM "chutar" o que não leu. | código |
| 2. Validador | Esquema, valores permitidos, citação literal por campo, valor escrito na citação ou conta que fecha, coerência (ex.: cliente que não é parte exige risco Remota e valor nulo; total ≥ R$ 20 mil exige conferência humana). | código |
| 3. Consenso | A × B em 10 campos críticos (polo, data-base, resultado, risco, valor, base do valor, processo de origem, pagamentos, honorários), com tolerância de R$ 10 ou 1% para arredondamento. | código |
| 4. Auditoria | Regras cruzadas com as movimentações: "Provável" pelo valor da causa sem trânsito nem execução, distribuído depois da data-base mas marcado em aberto, pagamento sem comprovante citado, mesma dívida contada em dois processos, valor 50× maior que o da causa etc. | código |

Repare que **nenhum portão usa IA**. O LLM produz, e o código confere.

## Por que leitura dupla + árbitro reduz o erro

**1. Transforma erro silencioso em divergência visível.** Um leitor sozinho que erra não avisa. Dois leitores independentes raramente erram *do mesmo jeito* no mesmo campo: se cada um erra um campo com probabilidade *p* e os erros são independentes, a chance de os dois errarem igual é da ordem de *p²*. Com *p* = 10%, o erro que passa sem ser visto cai para algo perto de 1%, e os casos em que só um dos dois erra (cerca de 18%) viram divergência, que vai para o árbitro.

**2. O validador pega a alucinação; a leitura dupla pega o erro de interpretação.** O validador garante que a citação existe e que o número está nela, mas não sabe se o leitor *entendeu* o documento. Os dois casos divergentes do exemplo mostram isso:

| Processo | Leitor A (sozinho) | Leitor B | Árbitro | Por que o validador não bastava |
|---|---|---|---|---|
| Cálculo homologado de R$ 11.000,00 (R$ 10.000,00 de principal + R$ 1.000,00 de honorários) | principal = R$ 11.000,00 e honorários = R$ 1.000,00 (conta os honorários duas vezes) | principal = R$ 10.000,00 | B | "R$ 11.000,00" está escrito no documento, então a citação é válida |
| Ação contra a concessionária privada que sucedeu o cliente | cliente no polo passivo, risco Possível, R$ 8.000,00 | cliente não é parte | B | a inicial cita o cliente como "antiga prestadora", então a citação também é válida |

Rodando o exemplo, o resumo mostra o efeito: só com o Leitor A, os totais estariam **R$ 9.000,00** errados (R$ 33.000,00 em vez de R$ 25.000,00 de risco Possível e R$ 25.200,00 em vez de R$ 24.200,00 de risco Provável).

**3. O árbitro gasta esforço só onde há dúvida.** Em vez de mandar todo processo para um modelo maior ou para um advogado, só os divergentes vão para o árbitro, e ele recebe a pergunta exata ("A e B discordam em `valor_estimado`"), as duas leituras com as citações e os autos. Decidir entre duas hipóteses com prova é mais fácil e mais confiável do que ler do zero.

**4. A independência é deliberada.** Erros correlacionados (mesmo modelo, mesmo prompt, mesma armadilha) derrotam a leitura dupla. Por isso o Leitor B tem outro roteiro, que começa pelo ponto onde o erro é mais caro (quem é o réu) e manda desconfiar de totais, e cada papel pode rodar num provedor diferente (`LLM_PROVEDOR_A`, `LLM_PROVEDOR_B`).

**5. O caso que nem o árbitro resolve vai para um humano.** Sem prova suficiente, o árbitro escolhe a opção mais conservadora com lastro e marca `conferir: true`. A auditoria por regras acrescenta os seus alertas à mesma lista.

## Estrutura

```
extracao/            pacote Python (só biblioteca padrão)
  estado.py          banco SQLite de estado (idempotente)
  portoes.py         portão 1: coleta completa
  dossie.py          monta o dossiê que os leitores recebem
  valida.py          portão 2: esquema, citações literais, valores e coerência
  leitura.py         leitores A e B e árbitro, com nova tentativa após recusa
  compara.py         portão 3: A × B nos campos críticos
  audita.py          portão 4: regras de coerência na leitura final
  relatorio.py       CSV final e totais por risco
  llm.py             provedores: simulado, OpenAI e Anthropic
prompts/             roteiros do Leitor A, do Leitor B e do árbitro + esquema do JSON
dados/processos/     5 processos fictícios (capa, movimentações e documentos)
respostas_gravadas/  respostas do modo simulado (A, B e árbitro)
testes/              testes automatizados
```

## Stack

- Python 3.10+ (só biblioteca padrão no modo simulado)
- SQLite (estado, fila de trabalho e trilha de eventos)
- LLMs: OpenAI (Chat Completions com resposta em JSON) e Anthropic (Messages API), intercambiáveis por papel
- unittest

## Como rodar

```bash
git clone https://github.com/cadubra2/extracao-juridica-ia.git
cd extracao-juridica-ia

# modo simulado: sem chave de API e sem instalar nada
python -X utf8 -m extracao tudo
```

Saída esperada (resumida):

```
[2/7] portão 1 (coleta): OK
[3/7] Leitor A: {'validada': 5, 'rejeitada': 0, 'ja_feita': 0}
[5/7] portão 3 (A × B): {'concordam': 3, 'divergentes': 2, 'faltando_leitura': 0}
      08002022320228990002: divergem em valor_estimado
      08004044520248990003: divergem em polo_cliente, risco, valor_estimado, base_valor
[6/7] árbitro: {'validada': 2, 'rejeitada': 0, 'ja_feita': 0}
      risco      final (A+B+árbitro)   só com o Leitor A
      Provável          R$ 24.200,00        R$ 25.200,00
      Possível          R$ 25.000,00        R$ 33.000,00
      Remota            R$ 15.000,00        R$ 15.000,00
      diferença evitada pela leitura dupla: R$ 9.000,00
```

Os arquivos ficam em `saida/`: `estado.sqlite`, `dossies/`, `leituras/{A,B,arbitro,final}/`, `divergencias.json`, `auditoria.json` e `relatorio.csv`. Rodar de novo não refaz nenhuma leitura validada.

**Modo real (OpenAI ou Anthropic):**

```bash
cp .env.example .env          # preencha a chave e escolha o provedor
pip install openai            # ou: pip install anthropic
rm -rf saida                  # para refazer as leituras com o LLM real
python -X utf8 -m extracao tudo
```

No `.env`, `LLM_PROVEDOR=openai` ou `LLM_PROVEDOR=anthropic` vale para todos os papéis. Para leituras mais independentes, use um provedor por papel (`LLM_PROVEDOR_A=openai`, `LLM_PROVEDOR_B=anthropic`, `LLM_PROVEDOR_ARBITRO=anthropic`).

**Etapas avulsas:** `init`, `coleta`, `ler A`, `ler B`, `comparar`, `arbitrar`, `auditar`, `relatorio`, `resumo` e `valida <arquivo.json> <n20>` (por exemplo, `python -X utf8 -m extracao valida respostas_gravadas/A/08003033420258990001_1.json 08003033420258990001` mostra a recusa de uma citação parafraseada).

## Testes

```bash
python -X utf8 -m unittest discover -s testes -v
```

São 20 testes: normalização de texto e valores, cada regra do validador (citação parafraseada, valor fora da citação, conta que não fecha, coerência de polo, limite de conferência, pagamento antes da data-base), a comparação A × B (incluindo a tolerância de arredondamento) e o pipeline simulado de ponta a ponta (totais, árbitro, nova tentativa após recusa e reexecução idempotente).

## Resultados no projeto original

Números agregados do uso real, sem dados de cliente:

- cerca de **1.500 processos** e **122 mil documentos** coletados e processados;
- numa amostra de **201 processos** com leitura dupla completa, **71 (35%)** tiveram divergência em pelo menos um campo crítico e foram para o árbitro. As divergências mais frequentes foram na base do valor, no resultado e no valor estimado, justamente os campos que mudam o número informado à auditoria;
- a regra "principal × honorários" (separar os honorários do principal para não contar duas vezes) nasceu de divergências detectadas por essa comparação;
- com a taxa de erro medida, o fluxo em escala passou a ser: leitor único validado, conferência obrigatória nos casos de risco (valor alto, caso excepcional, aviso do validador) e leitura dupla numa **amostra aleatória de 10%** para continuar medindo o erro. Este repositório mostra o núcleo, com leitura dupla em todos os processos.

## Autor

**Carlos Eduardo Brandão Benedito**: [github.com/cadubra2](https://github.com/cadubra2)

## Licença

[MIT](LICENSE)
