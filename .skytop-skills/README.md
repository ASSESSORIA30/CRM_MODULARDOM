# Skills gestionades per skytop-agent-skills

Les carpetes registrades a `../.skytop-skills.lock.json` (`.claude/skills/*` per a Claude Code i `.agents/skills/*` per a Codex) venen del registre central:
- són versions fixades (commit complet i sha256);
- abans de copiar-les han passat l'auditoria NVIDIA SkillSpector + SkillEvaluator.

El projecte no tenia skills pròpies. S'hi afegeixen les de disciplina (superpowers) i frontend-design per al panell.

- **Carrega selectiva:** carrega només la skill que demana la tasca; no n'invoquis diverses que se solapin.
- **Comprovació:** `python3 .skytop-skills/verify.py` (el projecte no té CI de GitHub: executa-ho amb `npm run check` abans de cada PR). Falla si una carpeta gestionada canvia, si una revisió no és fixa o si falta l'auditoria.
- **Personalitzar:** copia la skill amb un altre nom. No editis la carpeta gestionada.
- **Actualitzar:** només amb `tools/controlled_update.py` + `install_skills.py upgrade` des del registre, després d'una nova auditoria NVIDIA i d'una PR revisada.
- **Desfer:** `install_skills.py rollback --target <aquest repo>`.
- **Llicències:** `THIRD_PARTY_NOTICES.md` (avisos MIT/Apache upstream a la revisió fixada).
