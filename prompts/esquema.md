# Esquema da resposta (igual para o Leitor A, o Leitor B e o Árbitro)

Responda com **um único objeto JSON** (UTF-8), sem texto antes ou depois, com exatamente estes campos:

```json
{
 "numero": "0000000-00.0000.0.00.0000",
 "reclamante": "autor principal + ' e outros (N)' se houver",
 "reclamado": "réu principal e corréus",
 "polo_cliente": "passivo | ativo | outro",
 "especie": "ex.: Ação de indenização (JEC) - falta d'água; Repetição de indébito; Cobrança",
 "distribuicao": "AAAA-MM-DD ou null",
 "em_aberto_data_base": "sim | nao | incerto",
 "motivo_fora": "se 'nao': distribuído depois da data-base / encerrado (arquivado, extinto ou pago) antes dela; senão null",
 "estagio_data_base": "frase curta (ex.: 'Sentença procedente, recurso inominado pendente na Turma Recursal')",
 "estagio_atual": "frase curta com a situação mais recente conhecida",
 "resultado": "sem sentença | favorável ao cliente | desfavorável | parcialmente desfavorável | acordo | extinto sem mérito",
 "risco": "Provável | Possível | Remota",
 "justificativa_risco": "1 frase: qual ato (com data) define o risco",
 "valor_causa": 0.0,
 "valor_estimado": 0.0,
 "base_valor": "RPV/precatório | cálculo homologado | cálculo do credor | condenação (sentença/acórdão) | acordo | bloqueio judicial | valor da causa | estimado",
 "valor_calculo": "conta explícita quando o valor não aparece pronto (ex.: '3000 x 12 = 36000'); senão null",
 "numero_origem": "nº do processo de origem quando este é recurso/incidente/cumprimento da MESMA dívida; senão null",
 "pagamentos_apos_data_base": [{"data": "AAAA-MM-DD", "valor": 0.0, "forma": "RPV | depósito judicial | alvará ao autor | bloqueio judicial | acordo | outro"}],
 "honorarios_custas_devidos": "descrição + valor de honorários/custas devidos e não pagos na data-base; senão null",
 "honorarios_valor": 0.0,
 "honorarios_calculo": "conta explícita quando o valor dos honorários não aparece pronto (ex.: '10% x 5000 = 500'); senão null",
 "observacoes": "1 a 3 frases úteis à auditoria",
 "confianca": "alta | média | baixa",
 "conferir": true,
 "motivo_conferir": "por que um humano precisa olhar, ou null",
 "citacoes": [
   {"campo": "polo_cliente", "doc_id": "CAPA", "trecho": "texto copiado literalmente do documento"},
   {"campo": "risco", "doc_id": "1234", "trecho": "..."},
   {"campo": "valor_estimado", "doc_id": "1234", "trecho": "..."}
 ]
}
```
Números: ponto decimal, sem "R$" (ex.: `3000.0`). Valores ausentes: `null`. Datas: `AAAA-MM-DD`.

## Valor principal × honorários
- `valor_estimado` é **só o principal**: a condenação, o crédito do autor, a RPV/precatório do principal, o acordo ou
  o bloqueio. **Não some** honorários de sucumbência nem custas.
- `honorarios_valor` é a soma dos honorários de sucumbência e das custas que o cliente devia e não tinha pago na
  data-base. Use `null` se não houver. O número precisa estar escrito numa citação de `honorarios_custas_devidos`
  ou sair de `honorarios_calculo`.
- Se o documento só traz um total que já soma principal e honorários (ex.: cálculo homologado de R$ 11.000,00 com
  R$ 1.000,00 de honorários), separe: `valor_estimado` = 10000.0 e `honorarios_valor` = 1000.0. O relatório soma as
  duas colunas, então nada pode ser contado duas vezes.

## Citações: obrigatórias e conferidas por programa
- `doc_id` é o número que aparece em `=== [DOC <id> | ...] ===`, ou `"CAPA"`, ou `"DATAJUD"`.
- `trecho` é uma cópia **literal** de 20 a 300 caracteres daquele documento. Não corrija a grafia, não resuma e
  não junte frases de documentos diferentes. Para pular um pedaço no meio, use `...`; cada pedaço precisa existir
  no documento.
- Citações obrigatórias (`campo`):
  - `polo_cliente`: onde o cliente aparece como réu/autor, ou quem é a parte, se ele não for;
  - `em_aberto_data_base`: o ato que mostra que o processo estava (ou não) em aberto na data-base;
  - `risco`: o ato que define a classificação;
  - `valor_estimado`: onde o valor aparece. Se o valor sair de uma conta, cite **cada fator** e preencha `valor_calculo`;
  - `pagamentos_apos_data_base[i]` (i = 0, 1, …): uma citação para cada pagamento;
  - `honorarios_custas_devidos` e `numero_origem`, quando não forem null.
- O valor citado precisa estar escrito no trecho (ex.: `R$ 3.000,00` para `3000.0`), exceto quando há conta.

## Validação automática
A sua resposta passa por um validador. Se ele recusar, você recebe a lista de erros e devolve o JSON completo corrigido.
