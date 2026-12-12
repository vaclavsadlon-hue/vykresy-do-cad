# Přibalené wheely

Balíčky, které jádro v telefonu instaluje z vlastního webu místo z PyPI (`js/worker.js`, `EZDXF_WHEEL`).
Závislosti (`pyparsing`, `typing-extensions`, `fonttools`) jsou v distribuci Pyodide 0.28.3 a berou se z jeho CDN.

| soubor | zdroj | velikost | SHA-256 | licence |
|---|---|---|---|---|
| `ezdxf-1.4.5-py3-none-any.whl` | https://files.pythonhosted.org/packages/fb/d7/9f420747a1edf562cabff228f8d1f7a16530ad021ea6f84c775ca15dec9b/ezdxf-1.4.5-py3-none-any.whl | 1 333 303 B | `70a79ec7d40990f60453e3c87ffe9f668907ee061cf6f4c0a3794d032ec2b40e` | MIT |

Při změně verze: nový wheel sem, upravit `EZDXF_WHEEL` ve `js/worker.js`, rodinu `ezdxf-` v `CDN_VERZE` v `sw.js`
a spustit `python nastroje/zvys_verze.py`. Když wheel chybí, worker sám přejde na micropip z PyPI.
