#!/usr/bin/env python3
"""Viomi 0.1.14: extra rooms and clear Start status. No robot commands.
Upgrade from 0.1.13 only. Uses previous pinned installers for source verification.
"""
import argparse, base64, hashlib, json, os, shutil, subprocess, sys, tempfile, urllib.request, zlib, types
from pathlib import Path
VERSION='0.1.14'
BASE_URL='https://raw.githubusercontent.com/petec999/home-iot-telemetry/901d456b595b324fb6470b0252c6648cb3b2059e/home_assistant/viomi/install-viomi-temporary-walls.py'
FIX_URL='https://raw.githubusercontent.com/petec999/home-iot-telemetry/b3f3eb4ecdf95313b8e91420ab0b77acd63ee682/home_assistant/viomi/install-viomi-wall-fix.py'
BASE_SHA='ab3da31ce6c3d21ebeed6632accb55275817bb47cf92385a175b9c357acbed1e'
FIX_SHA='0ff53a1b457c2cd81ac42a2d710ef7e16f384f0c05bb70cf68774497cf68dddc'
BUNDLE='eNrVfdty40ay4K9APTsC0CpBpPpimxRap9tu7/SO+xIte8YeisEoEkUKEgnQuPCiS8SE4zjOB+y+TJzY/YaN9cNGbPhp3P0j8yWbmVUFFEBQ6vbMnI1tz4hAoSorKyszKzMrUbi6xxPB08EoToQ3X9/r3Dul/94KHuzH0XRtJTzNRGKN4oVI+ERYPAqsPBXJfiDGYSQCKxGjjEeTfMqh1lTwKIwmFkH1JKzTKJzN4yQDGNMpVA7jKC3KZjw7K24ScRqdRi+ffjs4efP01YnfPmy1WlgEfRFIwDNOgtRZMGsY51GQ+q/iSLid08iCf+HYiuLMCtMwSgGlkYB6zjRMM5bl86lwXStOrKmInIW74z/EGx6tnWw9F87KlU0jywmjjI2nMc+oOpYijl6YwnDDjKpiy2EKV0/arZY1htsVNl24nYSHqbD+wKe5eJ4kceLYr0IxT/gyDN7/EC+FtUznv/z0/ofk8t1fgkhY83gWivRydCmikNuuHMeKrdm37Du/l+AYHULGyVz2wKW+CM1F3xyz4x0+OvK/3V8d+Q9aNEVU8N3+Ggua0HpjdCysWZ6GFhS8+zdruZ6FPFlbLXb46G9//q8Abqbxgr4k1YHERBgkvqI9/uNsyJ6yZ76sVJYrHPm+Bzitjr498p/ueY8IzSGVrY++O/KfQdndmM7jS27Fw/QS2GFm8Yss59NInMMczdcaz0RkeRJZPUXHvuYg4s4B8hFwwC08E4QjOfmpyIhXruwwsJkd8ZmAH8mD9s1dk80tEpFwdM6b5zlkkb/oIew+g18C39+GVsjSLClYEqR1nE+nwJmjMyexe0/3/8T3L1v7nw32+1dt9rh1Y7OwqG2AiSpg2kc+ykPkQWE4d1z3yH/cumtcaysMRJStx+EFz1Ci8qEV8cslr9GfqNYJFd06RScFBTsVke7p4r57U8yY0jrOPFyJacqW7ExPnNQtn8eBSK32wSGqBysd8eggEktQW0GYUmMRMBopXIbjENRVxBfhhA+nwgK5ihNPQlNwWp736DNizMdw2W59RmB5moYTUHVdi0+nVpydiSSlB2I1muYBAB0n8QxmO4JZjpAmCurT4JyPgFRWkkeyxUwkE6hPmnUJcBAGH2VdK80nE5GSbqSKJEOoSZV6nYrUMwe+jU0UoYbrTKSFvpOFwMjL+2dYBj9PULXCP7wFpB2k7FH7bpZOQ55dFDN9BsrVN9S69zmgDcuF7rGLM+JjrV6734WZkdeH/a6mqZ/mM4cKwz5ptxC1WwIjFk67xdrtlut2szjjUx9h7QGMPd1W4hDnGQioLgOmUlfMxgZ2B/8CD4olsKBYMjuPyroaJLPHCach2B1HF7oH1C8SWV7AiATpPGbjrAADyxtj7uxOr39TmRsNrQN49lS7vt/rd5WUQLGSGuARLJ/D9EcZXabhpZBliVjINiP5JJ6LaCDvrlR/KC9JDHo2dA2dvDwLgdUVTKDxjh92yjtfX5ZF/W7ol3clIIVuWHaWRzBiB5S+W10DfMKCu4x+h25lIeC+P+xIWJVyGmqP94/kxbDfQUhDxstaGqth3+ddXX/P1w1KxIbxCtFiIxa4Hes31qrF1i22arN1m2QrjEBs03AhrJEAgQ5B0EYi7VqkTWGgoHoSkdgpaIhwPgdxXe/zVajlz1xhYE172Gq5B4ct5gzhsi0vR/sPPvtMXga6gsIPWXxdsviZSbt0zpEFnBloSp5koClnHiDjuPttufLPqCGofkQZxSwZ2r3T01WrjX8O+3s2k4LXW99fdpz1Xtu9v+y7/QqlUSEgr7l7eEV9uk8Km6tTZ0v8N8oTZLpzvwUyvMpqjKeHBSRH/AiiMSrq1i967eJfjwNdYWQ0TWuQcDW3ujx05QTr++E+h7F0AY9Ky9B1q/1Ibj8/IqUHMuOSLser3nkfVNAR75zv+e1qowv/vAnKRROUi36v1T8CFpbMHzJdeth3uxcboGke/VJYvXk8J9RdGLVByx6V9X2qX6WqrE0PkLoGLOCAWeqAyUR3mlLE+1QdSQucY5DI0Bpl31K5AGlLBv27+jwr+6yoPPqV5RMwbOclA5HaZ4oXsEMR5bBQcjC2iWUMZroQa18pue7Cl3A8MNNA7Hk+zRx4znoc7D4AxVowJwuYLx8XOLxgHAvauqDdx1lYwNz5M75y8ALGDQUPdMEDVeMh6BniwRJhpWBYRDwP3osIHIXPApdPoBJDbKd8Ngy4teg4+wiHUbeIjGuOCxeLo7ZcjkfY0dEjvAz2h3jZGcVRFka5KBv8xnqGFoK1jJMLwgcWsMkMZEgEB2c5+GmjGHyqiITK+hoWWLTZwSJN+DgrbQqwjQRYRvAAzBZUiEDbmaHnpEXmmwq1fJgl646qYBpy8seoB1aSmGeGUdEwHDTVpnzut6rMb2jKIQtABXRUxT2yG9qtI39x5KOdhrUXWLtUgHu8g39He+2+KQPIk+aK3ddsfFXYpfIX7FRYHuAWzAfV7UCVqFswG8LpFCocOA7NmnvfoSlz3Rt3Q+lu9uw+8duPO0Mg3kXFcible48p33zGIzCBE9M9f77KEpyzGSxOv3tKswbT/Cq2RmdIrBQMFj2jfwjBKKUa1osvUrL+wIpt8M3n6+JmEU/zeZbHObBMinenEVm4Z/FMoPGEtmbmlRxmqXZLMUzj0YXIBnweqjaeflgGGhAoH9WfE1rFc/zVNeQTRQZdfQK9qCKWiBQwCRgIXhiA2hiQgxJma/blV69fvz3RgDIxFTMBfGsVAQceDOZJPE/Zq9dvXz79avD87VtqoD2QKE5mAPVSkN+YfoDj2GBDf5NeXsTBZRytwcaY8Mt1ZC3f/8DTaA32Rukavv/X0oNKQZtVFCR5K2xOvn+hhis8RjV0GEMOvMEBnFfd27lybyW9wLslXrJvmlr21MM+w6BK6V0U5e6Txw9vHz7QGkSmccw0boTj9/jIM3z1RBo/CUl30demUXOVSF+6rE1Vb2CEZH3gTXOAYZn98lMC+AkQke240Zz0iMp9k2adDbZDkhSP+64makfiUxF1CbXwd88EiE8woE4czd6zdKKnWuuCRHyfh4kYQLfcKcMz+jEW9+xsBcRAs1ErkESAnQVOZZObx8/noUiW1iW/iN//6+jyAGZsnV7wc2CT9PzdX6zhNL7ggaYIYegDZj2bLo3AxRY+pLpgagBHgZsFjkgV2fJJA3Z/gilBgyu2LuJoHE5y8NYQp7/9+b9ZcfD+35eheP9zLfxAaNQJO+Nzk6wsrRNWT9uAnAFYxdNNreLQUIwJLicghXIQcTEAmckEjZLqmmUN43s9TPglxbDAEYJxXdJ43/9AA0zR/w7e/x/gzCheRqHAgcphDcERqDGL1BPFuAhLn8K7Bfp6cUY5AROFop62lEyRggogTWeb2oVqMlpfzVnzQAmTyXV14zboJEWTix1fsgRa0QuTcD0bhjxAmfV9Ki0LGoj0NUcKcesc1k/rPH//M2iTy/U8TAEjK4gBOQwEAoME60kE/BHa7iYu/jZcdiQGzf2WQBEH7GkNgjLnM5gsUI5rK78AfR7AEhwKWHgDQCo/F7O1V+NJ6gInj6fraETOqgBPrknSZY1lmJ0VJJ/C2mpOCongdpXRpXn0cWX3AiHmeOFsTJ+abZxCcMN8GbjHBwSwasUQL8dznC47gLUUuHlzuudoaWJgRC8hGGRXqtlHcZDdoi7EmW5U7lsC6dZlxKfikhRBY0S1CBUUkPxe0tQBIqpwUiKq8TEXFmOdL5t2JInQk6uTSExrREr5YoNEYC0veZgVs5pGfJ6egUsD/u1WLdWVcnyLvFc7SfzqGloMEWjbhUemwZ6UkVeW4jU4EVE2kFF8u18nrT/HiTXXP7oqFrle/6Zr0n9h2OYV+i80/dVE9Pd6ySbxP8jC+CqcAUUfP6ws3iCIhuC++0udSWge9Xo+N2cxFc38B+wHMMEdxuWnwnS1KYVpd67u3zeFjZUrXGfbyrfX1spXMhmzgfXCEbCQ/SdOii5WhmNt58haghvgWS9RPSbxMM64NRSXuIzwyLNvqkqoius8H07DkeNWtRKxzj9HLVU1ioJBDOiNw2S2hJHv+PYD75H3YNBqtT+xtwSl4wxW/USalbqh3aCvZnEAi26xvWdLix6WuSCGoUOTBvh/bCJyB7QaNoVyPh3G1ps4WP7y03lU6fWfLt1z/zYVvk1zkwpDuZ1/2Jr3LOEXlkFiMYmV7Z5vN5ApqOQ4dylcv6ZwXUabuBV8E72IbMPtUsoD4bVtJUC8/Y9Udt1U4GaGCCSS+s7ub5DT8Ix0LekX3b1/tlwPweGoWdTaglSwaqsGGPz+1UUHkbqQHs6FZGdpfRvahZnenGl4snI0TEqFe9MFuF4+R/PWScFAEL6NVLMZ0e6yOi+kGKtobbgW/tdJLrqFWCN5pgP0VsBoA6J+yQFGFQSGkaolMr71BlwjkSwEUCQJ0QXnGDUhw02sgM64OZZm8fxgzvNUHAw50Fz2N6WaFA/B0IG1TMA2NcP3hdbeVGZSEYXxoKbVzH+005JHG7ZubeUqQE7jFPf8SkesTpYGjjmh4CuP8mm8BLVfX7vMfwu/DGM41XEEwBQjwcDayqOCC0SSFNdnFF+a265761BgqS4hlLq0xdrskD2iSABUKQEXVSpRFVVN91nCaTPkmibBeYuLmQU+zyTOQHJuI0N15NL2QQZ2enYe6e1fm93Hsj4zloYtMH9jnSjdjWwF66mV8QsREbvEOczNCF1w5EJgFT61Xhy8xqsLrxkcMCXM9cevDrIdPEcXLuUzQTVSXd7cWbUXIHjqEa8PeBAMxEqM8ixOBufxEAPsNRjjEIzs6bqzKdoNwnuHSSHp+PWZKEWWJDJLeJTKDVcMRuPQU0trMGaNQfRRJOesUIcyPEjSHwCRLeIzK8etOivMUgscY5P6jXjJXTWQOjJ2/qUSrSwiKjyYhZtPy7tRPAN4GC3GxCGwzFYhhwVosMA46wGtxAfo09lsEU+9txJq4NgqrIAeTyfNktpTqcWbnhR63e1gZlL1IbgZZZvXc6QnnzrlAuB2MNhXf2qsCU2tyU1obFn4bNgKrcoalSSPyWgsckppTy7TATm6yIoMFt1IJgxULEuaKxXKdap1mNxF6RAMI/Ir4SEQ+vPPnldSKv8hE9s0g8bTxhk0QJvzVHsmF/6GB4Vx4HbQjPnY6ZUew985vxLIHRNMy6+YhJiXSM91DxQmp/04R/Eb04i5neahSCjF5FNvY9SIxe5LHnrn6b3OvYMD6w8vXr98Mfjm5PnbwdO3z5+eDP7QPo0cx7X8J9bVaQRDSsHK9mnH5S1MAbhjoD1h4UKOYvE0+JyCl/4cdyzlNZa+pYQDKJWZB9gyxfJngF0ExYPFki67p1F544/ziMjnXIDX4F6FYyc7C1OP3P1vXhx7Adqb0eT6eqN4nLlSPRYpKKovsEumUwLDCGj3pqtHFaW+fZZl887BwXK59JYPvDiZHGAO0UG6mNhFPbBSafPYf7Kzw3d3d3aGu7vck0E93/eH6hILJyKmvRgq1jf4YMrXmNODxfKyhD71nYxP2Giasgx8DejmSj7hPqwKOe5/eiMYaSae405PlGF1cK/GDjRxOVgFMMGvYBH14R6LEcqO7+M6QtmsUAeLPpdugY/XmkqcyKHJLrf23wKHwBSMeBKw3L1CNgSgO/n19U5eLO6K2pb9GlyUixDMOQoSWnEwulxnyguwLtGDR0ISiLK1l60KAF8nmIEl0nOuWnnghIL/s0ziEcAMYmvIL9dGwDi5XC+TX34aYeqkCXyYp+vra0SbLqsd6PhGNfh8Ec/yCDP+MAwdvv9ZnJsAkdt+DzxzfZ1LFlPQN9lxo3hcEoiCHJeUUIiWb35uJesU7d+1SvksuyQwwExvQYuKpQIL9ydgno3OnpXjW/DRscezLAmHOVhMx8SBwDRjMFGQyTK0PDUCb5THC+NVqaXvfkQ75N1fyp530IudCgogoMVm9z1KKApE6pQ9knJ2C8CFHSuj10ugawyzH13k4MLt1dtdX9tDdHLf//Dux9FlFL//91Fou3u2W2EQpa89zJSRvCfxkxReLDGHe+2UOLzWGyVWWLj2MFAaHpjm/LISLdMcJnuUkJ8mCV97YUq/Jo8CjGMviZdp2dtGBOHcwmVl3QC3CojgeFMRTbKzvdownxy2yrlKQJqA8S8xGjylAOBhS0uTDIKZnWgSSwrvYARbTl/JfeiXg2G6noUKDIerSw4zEJ7DlIFswfw5HGznGc/WUCyUhPERl7nJhSzqmaLNPt0BFt0YKkQGIr5M4tkXCZ84eQSLxTkMlqEGpQlVSwrm/HHW45jCMuy1+/CX9YaU0IJ3fSRb2dzVPALtvBT0qrMAdby4vl4oqsLgD0FDLTzM/Vg7r/LZEHe+0i8pwd113ewM5sCqhoJQD9D+Crjiw0Rur3RLHDFBTqv+l5gvjyk2dIGZ8oj5PiLsMqOsjWXtvuseea1WewNrZ8FCXEgQNFzPMU0q3Gu7v33Yr+P4JonTLL5492OG+et8ginisPDmckstBp9NwIRCCcrSu3+zPmv99X9W0F+lPvaLdARiUXoOW9fKAFOW+L1idJ7nrVI1IHW/Lu75qvpc3sNzOVkrRSWZ4b+6325hliD91XRIeof9/QTTzbzDR9fXSe8B3raLW/X0yYOW8RDuqpT5o0rnr0Uyjex+TxFCb0hLJjVslNLUGNG9ZE3TrPBBWU+7hYFj2BGqBS61O7IF+nHfvNAWSDkDw3jlU41wNvFkOqBawxn3K51dQVVWhMmwa6ZWl84YPVS8mxTl40xe4jqnnsugese2GeicZQdXAEaBwJWqKw2x34s11LkxcAT1NRW+AE+IroBw9FsxGWxQMvtgt4jkah6nIdKtA+weT2H16YZgN2edVvdyH9ZKseo87s7jEBOm90EUoyztRKAou1mcj872pXtMJTcFTA9LF+Kq1gx1EmZHpphcBbKQnvEwoVYyU2l9Cy7LMMjOOsB6v+2eiXBylsnrJsQ02oddBAuuzbJzFgbgqkgEQb1fBWE6h/4646lYdfHPfhAm0tDvjKDjWdSd8Hnn8XxFbYBTq03Uwy5omUm0T3vKHUyhF4mub8E6ngG0cZik2f7oLJwGV9i00+7iPOxTy85UjLNaix5PQr4/Bw8kFQGt+/2rIR9dTEgIOwueOPvwGJyrZL0PuMYJRl3gp7M8A0QIGll9+8BA4moME76Pi1Kn/QAQljUlkFQAvwQIhjBSsAAuGNmdT+Yrq0XA5jwSU6snSdgv6ICk3pEJSjzKjJp4NYOpC8y+Dz+k7xu7SyIEfBHES/AwMp30RgwsFQD3wJTfYke/OnGilNlo67tdqoj64ak2qxybLGuwiUqW21IRzbVn8QqqtqyWhRqP/mypPVdB4KfpHJjoLQZ28UUcDFG7XdADehjUVg+DJIXENAgXEicqqjehQt2ISGw2Wiqqa/IThnTlYaZB8ruvX37l20fgSMfR5EnjjpHl/O6pe3SgqhwBYIvo5J/eA/DIRQhdv+Ryeu/J0QHU2aiIuimJpylWkKxcPi3IvT/MotN7VoXHT+8hl0OzN2DNYL5EPJUbg/P4Ij7Pjw4ktCaoPAig3Z7VNC5xW0MZ2wZMJFs/eUqGfNmicYRICujuyzCeiixeio6Bqs7xwK2eF1941td5cpGnVKlxL9Sz/rgegtFZM2fB5BYXYLWUnlMSz+PL9ehcWClY+fPChECrD1wp6fkQSEaWexTju3GYIqasy6axgIqQGZ6W0ohbZpXv09pU0uloyodi+uQVvkhVHdBRGM3zzMIgAs4oSDW0AoNCGnNQ9LgFBaA6RuIM1mBg/dN7sH5bfww5sA2QaE44SPgfx1u4kQ1PlF+2hQfk6BrHiASwSAnHs/RX8rdMQ5eZ8ffwvS58eSt4cgKMgZN13sgF4gMYzpLAsxw6himdInX1/ZbxkPaFp6VUgBzV+YccCJB5MUZOwn15jat0Es5FsI7AbWHAk1mCvKqyTKEh+b5ztbG8nsmEIpkNxmdoxQWXIX//Q47ZveslyQSFmxQvSqfDNLSUxgJWE4mj9Bcua2jOfO+n/hOt077PwRc4IasK7MbUNI6Bqb6kTf0KYIpsPp96cSSTjru3PvUdDNZoSA5pe73TStYjl7EA42ZiXKN155P1BvfSfvNttagZYTNHxqws6/UQPSFPvukFbsmVVrKd7x2y0PS97TKlQJ9lkX5oqFR4DqpQP4BLKJAqroBEd1BM+D8vyukWijFLG8tIiuEeZUrXofwgKJIqoyiVtza9QQX2jyqWO+nqvYyiLt7IQmBcoxTubPemWNmx2itg+uqyWJozcv3VtWqrMAoHbh8rqJLsS1A2grYpq+Z6wWsFNI1ESWhki2k4upBcAVXBDvd35O/2SeUe0L/atPQrFrwa7zD4BhfBTZYqea3OiJq/MMIwCt/9OEH/H1P9gss1CB7o1J8xEgbCrVRPPQnBU5yJYY+XcSAU5xZlsiO6LZGi2xnQ6EVgFBThDwxjo9zcQh3JiXXa1qVnq5h9gFhxSm2q9KCpf4I5TwUTNVeRb7URpDEoARVaBvmw4rHVs6kFxtWGU3nZd5WRhhP/HB2RrzBeD8aXg62YgAEK3KDER1+oV4DcLrBvFs9xfecTSgVA/E2FRr6NL4roceLrfiYie6bevP18Clo3ewvUh+baOfbIW9rdTTzpKx33Cve+VUYC2swRMGHY/tv9xENfxD1QbV0jItDc5DtoAvhjC9mJ6/bJLy0mYQtNbOWzgYkf2UQcFA9exl7ronJ9LTy5TO74fuv6WvKDFiAVGfEJqiOkE6+D0d0PpLtGFhTKG4nd53wOAAQMV6H7InA1J16FQccoZ7yzYkP4v/bONf6fy3vHvenqojccsSwm+k4ioaQVRJLdH3thAIQwEfvYwSIYb1iQTJPUG/5qPPP5PxpLOa+BL8HdutaCeYIdg/aRBId+N6Zgk62qEShKSqxktXNbIzGS4EaAH3HX6NgbLQEg/p41hCErwUetyq5kHLVTC6culOIp4qLOiCRxD6N790fQERuhnO1hZA/vz2AJ9zgr5y7whm7BegUNblBVgvaRr/mhuixV5ysegEGKhyHAcEOZpHYJq8HNiA5qEEniXtU0sGoKj7wZeG1gknRvmvTvB7KLskbYduXftAZu77CcWnxIyvtGbURqFijjg67Sp3nFUmQzPz8uQvy0AaP16X85ef2KjoWIJuF47fSgnsx4nB0XryvQdbnhzeQ6iRsOdN+Xa9O84L9NdKrxQ3YndmxcLaKN4GOvl0vkilf3d3Ycvrub7+4qIukdl91dULoYb4QLeqSu8/JC75fpm3Gm61b2sIxCudG1u+vsjEFtf++MDQIVl65rUANXZF/u0X8cSboNVhUIJa9uHpert28KhAezOXPkYoGlyPCFQRUb4tFoMZmcpvq50ZpvnN2mhrYJVpP+AbeKJ+s0Py9eqfEajR4Dgx0QI1hXPQpoJzNHJWTjgTlN7mc19zy07D1HcY/v+zbYyyCq9rH9Rl507Df4IkkS4ybfMbqLev9W+5Se7W6GzMPAt7m99wVIAYx26bigzk5ImJwHj909ucHAAe1Z7ZGXgnklnEP2qYvsX9l+60rWlUZzblw30AeXh7K1ym2TM0M5Z7gP8McT5wpDF7ckShUZNHJ9H40nnuJsolhHUY7pjJmOgXGRNBbPO/J1C6aFoVPKBTMUCBYb6gS9qg7YHeSnMbWUlPyGtzc37laXIQwMViuS9Ku8sJRb+3oRMCRCHGulf31NL7gYG6axXD5yaKhS8q7U1Ehlnps3TQq8UARf0Ks6dVUQBh+sDLhKGMiL31I5ZitQDXXh+CbNo3c/bhOOY9tw0v6/ZTb1AhRTyVadMLhxJbEK5sC32tzt/iVSCeU+/gDmgLoqcaTy6oP4+7mDvLJfv05wtHGlz6djc02OhpkuQzuDuVxSNG3gprfxaoaRWSEnC1O53sgXFd3qOlRXYywxC+orOCYr4CvzeJAK7sWuPEpPKtGR61fSwNonZUJMGV0uQ3zA81Xh/9uf/4e9l9ACuWf/7c//nVaCSlLDsW1dwgJRK92zyyQEWCBoZfhAufnnipFKgvyHyNHHq2rsEN/SZZjH2NnginJfuOd5XknSPqnw0g6BUnWcXClKXrnwFukj+WYA5i5JlZn7VTFdf7iY3i622tL8UiAOlLtkiDL5lh9r/xo+WJOlTjJelTU81qRuuX+4wc5GsmQa80CAi09BP1aKHlNLLdPuLi+uhqyCXsFG2m3oKwU8Rzr8XmBqIeBaykxRDqVquzERtHHyOW4jA6kdI1VBIqi80cIrhd/Z9XWFMbU5Wo5x01aTISdnxdZl0uJcNtPuKT7TrsV8d3e+JT3nuOfMMZ1GerMupY4ckDsL5W0sx+BRUXxWiR0VuUfzeLqexHgUpkKmOC3RX2gketIVRryYvvxOX35rXq7dfvfGGCxYnj4m8sBYMYVGDgSTaHZ3t2YdHdsv7T0z4YYuMvDiYUBfhisROIeu651Dlw4sEcXlV6ga/4QqsjpCcJGd9IzPBcNDWmDJ5iNkTtyMvRCMdsMobXaHKlU5XNy+DY7jsym4UgmTB5hQgrA2ntAxMYRH87N9hZ2t0SQ2lKi6V/UWstxWQ9mEKMv3KdwIlDpsQHVB2zz7YjyGC7mjvp+C6gdx3lfgXfJ7FJ0kWbLbyQLCT0kxWSUhhiAAAmrbPQO4UvRUAWowlfIkdcHubjXPcObpzRoU+RFwlYtzWxbLUs03ODlOyd4Fn9gus38zbH/yeNyGAXsPHtuMkn1wNZBbzXT4B26MV1LDxrcZEjhN493d7f54GedOMMg9loaHJmhhGSZ1A6SLQ6wMRb3ZBKOHcbRaweMRjEBXP7a9w09BBrw2Dq54LO0Ok8Aq1lBzqP0mh3oDg6pXVMEDun+EHY/HY/h5hSfdVswgu0hrUzFmQ+v0VSTS44XEy3w41iN9pEOotaclhXoEhcHf7/qyDf5d9/s1DEsE38q0YsLrxohoqVT8X2cG7+RVJZIajAMra6pjS+lmRElHGTdngSUU06rZ0yUxy4iIukKzpOpwlPNeRPivfsVua0MchTLEo81Qyk2Bl8bKFHGF3O7uzljb4ZTvmfhPNsTA3XCfjIzBKSXw+js7qXRD625qYU+pCUnI/fAbXJEy1GnsappKbMNkl1beX/+3NeLvf5BJpXu3GPHO2gXpLBqlZfJCerlOs4u4SOyWSLpXpeIY0u6Y3A2kM/ZqiLJiX5Fu+y5AGbrDwh2TrkBFBcjtIB3QA38AFL8oG+SkUWsA8mJPvxnwjqqwu2vYglqA6Enqq215eJaEeLaOFITra3xzHdZB3Dd2egO26IPhADp10axTSekSQJXQDCzTxlHIAJt8BCYS/M/AWobr1X33+1zk4mUIVm/G0wun2KasmNtoW9f2zytcIefq+tqps46m0HHpDQRxmr37yzxaW0v9bsF6hmkt6IZof6Nj/2d6zxVcEZn1oviEuOzdj9XjLJodyYYcdoSLAcR6LoAns1cpRVCN5diWWYRLnuA57jJ9kP1mOPzkM1C5hZGltyEoNQb3IMBEm0ymYFjI/FSbFWy2u0saDKRdySs6YriPX3DRDlW4vlbPFV+qHUsdde4W29syX8rfMXowKqkkjGotekI71xud7hSqUXW/matQtZzMBDubqZiqNFxcHJrR0GQVWePY/uYiWZ/XE/EwANyYoWcb6m608EGwtM3DchqIX/W1/A1PRKcGaFOpotQIxO7uaHHsjBaePgIZgKCmPVaZ/7/8NAW2SuLLeYznnwDTYmhghkz1rJ6fJ7HuYLjbAIjrtVsY8W0w138rwVJ2vnMp0gse4XosrBCz7PDtCQIgjyrV6OCBG5Ppux8D63K4zqxL1Ls/g2/tUXjE7dTfr+IRnhoA61X1lHjPLuUgy9MKRXpaiR3bH5REaHfA+NupWX+G9jvWIeF6YmgQ4wskINHy0CrCi3K98vc/r5eY6hWOzizjVRNcVzFjXa/Hfa0vn8UxveCorFxcXSrma5OznjfssklmOAZe8IwzKmU+vF6nTS+d5IcpoSnFnRUSK51x6H4HF/QipR5tj+JGO+KywwZnnCsDYfNJ+faQ4uKq01Abh4tcbhaolYOsJdW79kfMBClK+INLI1lUvon2y09L7TM4xTty8RBMIWBEUATl8t0LWdLHJbyGgF4EXb1GDik3S+ZjQJfwv9fUFUoTvveyJyd3Dz0BPIb0vtdqHT6qCpY1++v/ItmiapVTS4+pecTppDJlyUVcpTBKEeoOP1YrDz8uHcvYrcf4nHZp+rcleGzutm+LpzfsmzE8ja1hS956CboDxFFar6B7wH4LYiINiNo5GGXeljSoDX4ZaivBTGqSzp4Sm+vrXl9PchIvqyl4UACe6cbcK8+NBRtM8U2a47k7QPoPW5jKzQi0rv8Bk2zA3AB/jFNCAdpm6hnLvl5vg8ZcMbln5RDKXaBRQW0WlFpBlcHjmqXWsM7vaGOtGGtl96Fp4B+/J2FaWNW3gsp0ZZDMcWX/odHvOab5v762G3fQbLfJ+NtTy9KapLl4XzWtjM5wBenV31/vaDA1w2k+u9vzqKc/aafbYBDT7S5eiy/fJaPlxHTD3Y2MAQR54xL0e+weno8yUIf1lUcnvx6P0dmx8GlKRwYIOkyZKtL5IoWJZeUpnliSmceX/O4p2Oz5sDw/mU4Wpq7kCSXqZOH7p2Ay+PJmGg49eTWYxUGOZvJimZEKKc5Exnym2QfWV2cjyGNAyQS3nuKDzwGOk0dhRnW/hj+f87T4OhIem0B4jvAbHSkeWjU2TzBa0ZGB+oMr9AERpydP+Gm32GN8Y/ARXH3GHvRd9pAdmoeeASjMtRZJ9vx7MLUcZ9Urv8jRZ3BH3+KgK/wSB10YH+Kg++ITHADfeQAdY9feQ300UYF/FA/y6AKDDWoMG903DKQcAr7aeQjoFyfTs16/oQt5DttGBy9SPJXMaSQVQCfYbbcymBpsmKnpAGOtYgDcNihP0d6YkaV/5n/aanXnPnbBya5Z3j9zt56R/vCwxR4+bLmdOZ1//vBRi05Af/hJq+8rLA/77v3D7aesQ2sGzTYgPC4htPu4ubAdQgsgtEsILQXh0IDQqiHRxHpzl772092Y3DrnPMJYYFMto85hYx08WnJVsAHM3PY61WPbYYYbe6zUwgBEedZc79B7xLzPHrEH8HvoPXzU/2AQdOS8HGeNlYY8GMhvTJHarPMPzoxEgM5EAQ7F/9qADP3Kr5w5Njh1tguF+w/aVAwTXDvYjE5IM7B9i+d0pU55UJfbqR43Kj/9ZHP90ayOjdqo/HaWytW8qQ8ozrMUPJKBPLt+gIvkLTJunusHQ3qElGWf0EjY/kP2CfsUpqrX8uQTj33i9bd1SGdq1cXvg0ZdQ+JTQOEzA4VPNrrE76MM6LyCD1PBbSbFBf4hH2/wstJIBiPfLTMEbQMxFaseFBhsIf0ITCB6H9MBLTcTzrOnJ89dF5ldvVPTrwpffZ16qc72KZaqF2mMx5kFTzEJJYzrK1d5zhBdnYjsm83ZIizH4Qpzy33dAyyqlN9gPvQMIIpUS79SYSlLaVKrT6io1mfqI+EkEWTDhnMlfYMna+2XZTIGjf8lmKeOdJoG0umRQOvr7Syd+FfqfKmOTik0T5ltGydBdkbG8d8SXPVwyI68AwDx3NaZdPIosI6S5oUUYSXQ5duFhlgbUqh9onLyEKYp0vXTc/nMo/O9JFWYHqS78dmlW0d9aI5awzAPPd02bn1oVjFQOimrUzoAxQFZ5Te+ysFJCcrAAhvod5ZTaRFuGa2chYIkW5YexSHyoODiiHaQLzVyuKJOti1flfbymNhKY3U6Ky008vuDzJzZ22y8mVd+G4MG7hgDW3pUpM7ZwkwKx3WZgY3bSECZU7dBMWT1LVRrZB08ejmdKFZWeXo3H0gdPEW3ol4jp2CzLbPRPJZE4F7HgD4XWLEmP26F2TI+zdmslIVQYAbxjbuFNdHgJF7/56BRFSrw327BBBwb7FPKB036BE+z/Jh5L7gMkxe36E2cyQJxebRcjUEMkQb/Hr9icYMpON/7JniPYIBhM8H9qgnuLG2yEjTqyaNz+3WTY0tlOm4X5e1SnmawpVZxADHTKFI8JGXzKY80nniN9ZnS7c3KhA5oYp/cNi3g+DQrrbumonJurswmDWPvK5wTt4s+vPygYVm1PKBVfyILr2VaH9UvvvRWlJuH1BofUFDHmTrjiN3H+XH1N+zGkSMLNlZczHT0cRsj9U7A054KPBMODLMRKLHGc1J9feM2rFoV1qIvL2yaTDgi1qudRVvhE6ZXGrffZN9VdA9+2aVSiY5m1XWKE1tvm2mpEPS6+RHz/ev0RqP4GbbKrcpCqVIRTMT/G0SVKYAI3KHW8KSPgT7N8NcotDtsQa1zU2brXgCxoX3/8cObf8SIpcF1GoVjazBAi2Aw8H17AA5SGA0G+lsWaR5mwq+Emk6wyOkVZeqLfPjoK0ykTCifEm/pFT1t4zuZ8VFrpwhjMdNRcPtu5ZtbRr8r6uBtjgeyOCBYQzzmaO0fuh4e0E1out6Spyf5aCTSdJxPHX3M9Mk6zcTs+QrWs7ZbCxgWp36q7IXUV8fIOvYYX8FfzMqCxQzPCCAql4XyHh5QKmRRrBIHtTf0Jb8Qn/MkuCrO2nLcqxurEjSHe33mJ9zoo+RgfcUDBpZ2lx6rvRb9WIZdb/SxmaNs5S9mKmVP76xcmceUdjQmTKa7d65UvnuHYvIA7obeBwRLyhrRC+0Y+OXBl2AAnQCfUh6W3IEcDIIwoXdpbIOUmHyXZ+NPbVdv5TkHp6c3p6fu6akDf7unp+n9/3QATD2Nh3z6dRGDfruRs9M1qlRf+fSrt10KBQO5YezADS8iPXQcAQOilCPKo8xvNRxieiXnkfZOR0qV1zZTuctqJUMXX28FkHt7xgmqKvkIujUHxixKvcLSGvLF5MGs+JFYFsxC66k8y9C/kmny8kDKm25xoKdK3jLP2gRrqICZQ0OlZzpXM5j+KzQN0K1h2Yq2fG+MA9agb/CWHdc4Qg1Bie9VrpI+/pThpkP1mMXikMVuc21AqFafRmKm3WOWn71sY3yc5qIGptyNsel8Rtsg/ib0u7BpOInSl/vJhy3KUJo6ZFTegQlFd6qYNEHuYXqScc6rfzUHwwSmE7gVs29gRu/qiQ6D3doTgKQt0joZ8ogveDjFPRr77i70SaUfRlqT5/SW793jkCcMVXtokD19tKlUh22XlQf31lGrokBkgFnfAFBqUlfyNMqjM/ef9DDJ/n67xTCpHn7B/vYeMu8R/raZd4ihRdygeMgwlFtvSk3YvoJRtNEwoO0hhoMesf02tVZjpTfeU8pGq+CxhxAZpf3P6fzPOrwGujXAmhvt2njRrrZE7RBPBazUE8d+8/TkBDN55GObNsjoa2WwWh/I85j25Sn8tJVmq123GaipwRxfkZG7brQ/hsvDNBzqzbE3cHsazX38hQUD3ejBwFXHyJRHfMt1ImXGJ8bl2CzU/IAVKF/fbzOH9zrtR0Dlsrh4kaJIHaEP2LaLA8QJQ9p5c4rzw3GV133aCtVLQPv0lL6qUimQHxQ1vmlafEdVHeYGbdxNsKf3bOA1fNPqzO7gX9zrS8/44aPHDjxwvTOxCkLcAQB9e3qPWdCgCKt2isCs/MgtbZCwjwJY/RJUWqWGPnO9kSCn9/A7IOVneXQorrThW6yMiXSubhh6KR2sbHzGCugIlg9Yy2CMUSN8fgMD/RXg1ZeyPrKnxkmpBBfLLhfmx7nM7vWV7DlbqamiTReDMWqfrK19S/a0Mhcf2a8a/MbnaTe+6Weg2MyPtVB1pyF6fVNw4p1VmcGu8juCZYG7jfzGCMkNqQfYGH4WEj+bNh+E0ThW2NzZSNGoeFqnzQbYrbxR2QyTX9OU8Qtj943CzBg8Qde85IfKp1W280b57a/TzU+6GB8Gw8GUXwXbrPqB2N05UvktUz2rd32Nq8wOpQ8aX8T6BEV17B2X5+HFSzHBTxlV0VYvnvlGf5vkk/jUue0uvGSunjwG+rZ+63BvIVD1IxPAUcz41oRMm4GLRBDX4yUf4hEMH/0Finv/wf2pDLbtHKqb4te5CzBVRWYWyi9zNKw4t0cWcLgRG+c04p5jl18FB3PCZuWy7TL9sPw+un4+03EDI/RCjvj8IOrSlUffBBuQOwidSf+VPqOlXn7CiMDN/wUlGz0y'
BUNDLE_SHA='e7ad2f74989e27ed04e0d5da0e185111aacfe0a713daa8626ba5d93f32389e7b'
NAMES=('areas_core.py','areas_manager.py','areas_ui.js','test_areas.py','test_areas_ui.js','make_patch.py')

def sha(raw):return hashlib.sha256(raw).hexdigest()
def pinned(path,url,expected):
    if path.is_file() and sha(path.read_bytes())==expected:return path.read_bytes()
    with urllib.request.urlopen(url,timeout=30) as f:raw=f.read(200000)
    if sha(raw)!=expected:raise RuntimeError('Nieprawidłowy hash poprzedniego instalatora')
    return raw

def bundle():
    raw=zlib.decompress(base64.b64decode(BUNDLE,validate=True))
    if sha(raw)!=BUNDLE_SHA:raise RuntimeError('Nieprawidłowy hash pakietu 0.1.14')
    src=json.loads(raw)
    if set(src)!=set(NAMES):raise RuntimeError('Niekompletny pakiet')
    return src

def load(args):
    base=types.ModuleType('base');base.__file__=str(args.base)
    exec(compile(pinned(args.base,BASE_URL,BASE_SHA),str(args.base),'exec'),base.__dict__)
    # Wrapper from 0.1.13 contains a verified compressed source. Extract, not execute its main().
    import ast
    wrapper=ast.parse(pinned(args.fix,FIX_URL,FIX_SHA));v={}
    for node in wrapper.body:
        if isinstance(node,ast.Assign) and isinstance(node.targets[0],ast.Name) and node.targets[0].id in ('BUNDLE','SOURCE_SHA'):
            v[node.targets[0].id]=ast.literal_eval(node.value)
    raw=zlib.decompress(base64.b64decode(''.join(v['BUNDLE'].split()),validate=True))
    if sha(raw)!=v['SOURCE_SHA']:raise RuntimeError('Uszkodzone źródło poprzedniej poprawki')
    fix=types.ModuleType('fix');exec(compile(raw,'viomi-0.1.13','exec'),fix.__dict__)
    return base,fix,fix.sources(base.sources())

def sources(old,extra):
    scope={'__name__':'patch_014','__file__':__file__};exec(compile(extra['make_patch.py'],'patch_014','exec'),scope)
    return {**old,**extra,'walls_core.py':scope['patch_core'](old['walls_core.py']),'walls_manager.py':scope['patch_manager'](old['walls_manager.py'])}

def read_target(base,root):
    data=base.read_target(root)
    for n in ('areas_core.py','areas_manager.py'):
        p=root/(base.C+n)
        if p.is_symlink() or any(q.is_symlink() for q in p.parents):raise RuntimeError('Unsafe path '+str(p))
        data[base.C+n]=p.read_text(encoding='utf-8') if p.is_file() else None
    return data

def transform(base,fix,old,src,newsrc):
    c=base.C;js=base.JS;out=dict(old);manifest=json.loads(old[c+'manifest.json']);version=manifest.get('version')
    if manifest.get('domain')!='xiaomi_viomi' or version not in ('0.1.13',VERSION):raise RuntimeError('Wymagana wersja 0.1.13 lub '+VERSION)
    suffix=src['walls_ui.js']+fix.PAUSE_JS
    # Later crop, position and native-floor bridge patches may follow the verified wall modules.
    if version==VERSION:
        for n in ('walls_core.py','walls_manager.py','areas_core.py','areas_manager.py'):
            if old[c+n]!=newsrc[n]:raise RuntimeError('Zmieniono plik '+n+'; nie nadpisujemy')
        if old[js].count(suffix)!=1 or old[js].count(newsrc['areas_ui.js'])!=1 or old[js].index(newsrc['areas_ui.js'])<old[js].index(suffix)+len(suffix):raise RuntimeError('Zmieniona karta 0.1.14')
        return out
    for n in ('walls_core.py','walls_manager.py'):
        if old[c+n]!=src[n]:raise RuntimeError('Zmieniony plik '+n+'; nie nadpisujemy')
    if any(old[c+n] is not None for n in ('areas_core.py','areas_manager.py')):raise RuntimeError('Istniejąca inna poprawka obszarów')
    if old[js].count(suffix)!=1 or 'VIOMI_USER_AREAS_V1' in old[js]:raise RuntimeError('Zmieniona karta 0.1.13; nie nadpisujemy')
    manifest['version']=VERSION;out[c+'manifest.json']=json.dumps(manifest,ensure_ascii=False,indent=2)+'\n'
    for n in ('walls_core.py','walls_manager.py','areas_core.py','areas_manager.py'):
        out[c+n]=newsrc[n];compile(out[c+n],n,'exec')
    out[js]=old[js]+newsrc['areas_ui.js'];return out

def selftest(base,fix,src,newsrc):
    with tempfile.TemporaryDirectory() as tmp:
        d=Path(tmp)
        for n in ('walls_core.py','walls_manager.py','walls_ui.js','areas_core.py','areas_manager.py','areas_ui.js','test_walls.py','test_ui.js','test_areas.py','test_areas_ui.js'):(d/n).write_text(newsrc[n],encoding='utf-8')
        for n in ('test_walls.py','test_areas.py'):subprocess.run([sys.executable,str(d/n)],check=True)
        node=shutil.which('node')
        if node:
            for n in ('test_ui.js','test_areas_ui.js'):subprocess.run([node,str(d/n)],check=True)
        else:print('Node unavailable: browser tests skipped on this host')
        old={base.C+'__init__.py':'# init',base.C+'coordinator.py':'# coordinator',base.C+'manifest.json':json.dumps({'domain':'xiaomi_viomi','version':'0.1.13'}),base.C+'walls_core.py':src['walls_core.py'],base.C+'walls_manager.py':src['walls_manager.py'],base.C+'areas_core.py':None,base.C+'areas_manager.py':None,base.JS:'class ViomiRoomMap extends HTMLElement{}\n'+src['walls_ui.js']+fix.PAUSE_JS}
        new=transform(base,fix,old,src,newsrc);assert new[base.JS].startswith(old[base.JS]) and transform(base,fix,new,src,newsrc)==new
        assert new[base.C+'__init__.py']==old[base.C+'__init__.py'] and new[base.C+'coordinator.py']==old[base.C+'coordinator.py']
        later={**old,base.JS:old[base.JS]+'\n// VIOMI_NATIVE_FLOOR_BRIDGE_V1\n// newer UI patches\n'}
        upgraded=transform(base,fix,later,src,newsrc)
        assert upgraded[base.JS]==later[base.JS]+newsrc['areas_ui.js']
        assert transform(base,fix,upgraded,src,newsrc)==upgraded
        assert transform(base,fix,{**upgraded,base.JS:upgraded[base.JS]+'\n// future UI patch\n'},src,newsrc)[base.JS].endswith('// future UI patch\n')
        print('PASS: existing native floor bridge and later UI patches preserved',flush=True)
        for bad in ({**old,base.C+'walls_core.py':'changed'},{**old,base.JS:'changed'},{**old,base.C+'areas_core.py':'unrelated'}):
            try:transform(base,fix,bad,src,newsrc)
            except RuntimeError:pass
            else:raise AssertionError('Unsafe migration accepted')
        if node:
            (d/'combined.js').write_text(new[base.JS],encoding='utf-8');subprocess.run([node,'--check',str(d/'combined.js')],check=True)
    print('PASS: 0.1.13 migration, preservation of earlier UI, idempotency, unsupported changes refused',flush=True)

def install(base,fix,root,src,newsrc,apply):
    if (root/'viomi-map-manager/floor-control/pending.json').exists():raise RuntimeError('Przerwana transakcja map; najpierw odzyskaj mape')
    old=read_target(base,root);new=transform(base,fix,old,src,newsrc)
    if shutil.which('node'):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'installed-card.js';p.write_text(new[base.JS],encoding='utf-8');subprocess.run(['node','--check',str(p)],check=True)
    if not apply:print('DRY RUN: compatible installed files');return
    ws=base.load_ws();url=base.RESOURCE+'?v=user-areas-'+sha(new[base.JS].encode())[:12]
    try:
        res=base.preflight(root,ws)
        if read_target(base,root)!=old:raise RuntimeError('Concurrent configuration change')
        if old==new and res['url']==url:print('Already installed');return
        backup=base.backup(root,old,new,res);print('Backup:',backup,flush=True)
        changed=[]
        try:
            for n in ('areas_core.py','areas_manager.py','walls_core.py','walls_manager.py','manifest.json'):
                key=base.C+n
                if old[key]!=new[key]:base.atomic(root/key,new[key]);changed.append(key)
            if old[base.JS]!=new[base.JS]:base.atomic(root/base.JS,new[base.JS]);changed.append(base.JS)
            base.resource(ws,res,url)
            if read_target(base,root)!=new:raise RuntimeError('File verification failed')
        except BaseException:
            for n in reversed(changed):
                if (root/n).read_text(encoding='utf-8')==new[n]:base.atomic(root/n,old[n])
            try:base.resource(ws,{'id':res['id'],'url':url},res['url'])
            except Exception:print('Check backup:',backup,file=sys.stderr)
            raise
        print('SUCCESS: Viomi 0.1.14 installed; no robot commands. Restart Core, then reload frontend.')
    finally:ws.close()

def rollback(base,root,folder):
    folder=folder.resolve();parent=(root/'viomi-wall-ui-backups').resolve()
    if folder.parent!=parent or not (folder/'backup.json').is_file():raise RuntimeError('Invalid backup')
    report=json.loads((folder/'backup.json').read_text());old=read_target(base,root)
    if set(report['files'])!=set(old):raise RuntimeError('Unexpected backup files')
    for n,v in report['files'].items():
        if base.sha(old[n])!=v['new_sha'] or base.sha(v['old'])!=v['old_sha']:raise RuntimeError('Changed files or invalid backup; do not overwrite')
    # Rolling back to 0.1.13 would discard new area profiles on next save. Do not lose data.
    for path in (root/'.storage').glob('xiaomi_viomi.temporary_walls.*'):
        if json.loads(path.read_text()).get('data',{}).get('areas'):raise RuntimeError('Istnieją nowe pomieszczenia. Zachowaj ich kopię i usuń je w HA przed rollback.')
    ws=base.load_ws()
    try:
        res=base.preflight(root,ws)
        if res['id']!=report['resource']['id'] or read_target(base,root)!=old:raise RuntimeError('Concurrent change')
        changed=[]
        try:
            for n,v in report['files'].items():
                if old[n]!=v['old']:base.atomic(root/n,v['old']);changed.append(n)
            base.resource(ws,res,report['resource']['url'])
        except BaseException:
            for n in changed:base.atomic(root/n,old[n])
            try:base.resource(ws,{'id':res['id'],'url':report['resource']['url']},res['url'])
            except Exception:pass
            raise
        print('Rollback complete. Restart Core and reload frontend.')
    finally:ws.close()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',type=Path,default=Path('/tmp/install-walls.py'));p.add_argument('--fix',type=Path,default=Path('/tmp/fix-walls.py'));p.add_argument('--config',type=Path,default=Path('/config'));g=p.add_mutually_exclusive_group();g.add_argument('--apply',action='store_true');g.add_argument('--self-test',action='store_true');g.add_argument('--rollback',type=Path);g.add_argument('--extract',type=Path);a=p.parse_args();extra=bundle()
    if a.extract:
        a.extract.mkdir(parents=True,exist_ok=True)
        for n,s in extra.items():
            with (a.extract/n).open('x',encoding='utf-8') as f:f.write(s)
        return
    base,fix,src=load(a)
    if a.rollback:rollback(base,a.config.resolve(),a.rollback);return
    newsrc=sources(src,extra);selftest(base,fix,src,newsrc)
    if not a.self_test:install(base,fix,a.config.resolve(),src,newsrc,a.apply)
if __name__=='__main__':
    try:main()
    except Exception as e:raise SystemExit(str(e)) from None
