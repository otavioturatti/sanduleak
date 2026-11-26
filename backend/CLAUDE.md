# CLAUDE.md do back-end

Vale tudo de `../Sanduleak-Project/CLAUDE.md` e `../Sanduleak-Project/AGENTS.md` (sem travessão, sem dado real de saúde, sem segredo no repositório, sem Artifact, commits sem coautoria de IA).

## Padrão de testes (sempre carregado)

- Teste comportamento (entrada/saída e efeito colateral de contrato), nunca a sequência interna de chamadas.
- NUNCA verifique ordem de chamadas (`Received.InOrder`, `MockSequence`) sem requisito explícito de negócio e comentário `// ORDEM EXIGIDA: <motivo>`.
- Não mocke funções puras (mapeadores, validadores). Use a implementação real.
- Um teste por classe de equivalência. Não repita variações triviais nem teste a biblioteca padrão.
- Crie entidades pelas Factories/Builders do projeto. Não monte objetos grandes à mão.
- Prefira Fakes a Mocks para repositórios e serviços de fora.
- Regra que mora no banco (RLS, imutabilidade, cadeia do registro) se testa com PostgreSQL real em contêiner.
- Nomes em BDD: `Given_X_When_Y_Then_Z`.
- Sensors antes de concluir: `dotnet build -warnaserror`, `dotnet test` e `dotnet format --verify-no-changes`.
- Para revisar ou gerar testes com checklist completo, use o agente `test-guardian` (`.claude/agents/test-guardian.md`; a versão do Kiro está em `.kiro/`).
