# Localization

The repository ships translated project overviews. English is the canonical specification.

## Supported locales

| Locale | Language | Project overview |
| --- | --- | --- |
| <code>en</code> | English | [README](../README.md) |
| <code>zh-CN</code> | 简体中文 | [README](i18n/README.zh-CN.md) |
| <code>zh-TW</code> | 繁體中文 | [README](i18n/README.zh-TW.md) |
| <code>ja</code> | 日本語 | [README](i18n/README.ja.md) |
| <code>ko</code> | 한국어 | [README](i18n/README.ko.md) |
| <code>es</code> | Español | [README](i18n/README.es.md) |
| <code>fr</code> | Français | [README](i18n/README.fr.md) |
| <code>de</code> | Deutsch | [README](i18n/README.de.md) |
| <code>pt-BR</code> | Português (Brasil) | [README](i18n/README.pt-BR.md) |

## Adding a locale

Create an overview under `docs/i18n` and add its link to the language index. Keep runnable
commands and contract fields unchanged. The fictional journals and CLI support English and
Simplified Chinese; overview availability does not imply localized agent behavior.

## Translation standards

- Translate meaning rather than sentence structure.
- Keep commands, paths, environment variables, and API fields unchanged.
- Do not translate brand names or protocol names.
- Prefer terminology commonly used by software developers in the target locale.
- Preserve security and privacy statements without weakening them.
- English is the canonical technical specification when a translation is temporarily outdated.

## Course translations

The project overview may have broader coverage than the complete course. Full
lesson coverage is tracked separately in [`course/LANGUAGES.md`](../course/LANGUAGES.md).

A full course translation lives under `course/translations/<locale>/` and mirrors the English
syllabus, 8 numbered lessons, glossary, and rubric. Follow the contribution and human-review rules
in [`CONTRIBUTING.md`](../CONTRIBUTING.md#translate-the-course). Do not label a partial or
unreviewed lesson set as complete.
