"""Registro único de campañas analizadas. Ningún script tiene una campaña por defecto.

Cada campaña tiene su raíz de datos crudos (solo lectura, fuera de git), su carpeta de análisis y la
identidad de código registrada en los estados de sus instancias (`state/<fase>-all.json`, campo
`identity` sin la clave `input`, que es propia de cada instancia). `abrir()` comprueba esa identidad en
todas las instancias antes de devolver la campaña: si una raíz no corresponde, el script se detiene.

Uso en un script:
    from campanas import argumentos
    C = argumentos("Descripción")          # exige --campana c1|c2|piloto
    C.raiz, C.instancias, C.consolidado, C.out, C.tabla("is"), C.escribir_json(nombre, objeto)
"""

import argparse
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
ANALISIS = ROOT / "analisis"

CAMPANAS = {
    "c1": {
        "nombre": "H4 original",
        "raiz": "campaign/h4-c1-ce51d79",
        "carpeta": "analisis/c1_original",
        "commit": "ce51d79c487136ae4d5ace59d590e0197f8b7dde",
        "identidad": "fd1f796df9c3b4901918bd8eccb0cfcbcc6ade19996ff7a6391b848d90da76c2",
        "instancias": 200,
        "nota": "Código original: 175/200 instancias abortadas por inventario negativo de orden 1e-9.",
    },
    "piloto": {
        "nombre": "Piloto de tolerancia",
        "raiz": "campaign/h4-piloto-tolerancia",
        "carpeta": "analisis/piloto_tolerancia",
        "commit": "e471a64fc2724d6b955f2f20906d61c9b4755dad",
        "identidad": "ad3226aabf7b50cbcf3abea3a6e5acba7afbb3ab09f350a21e4f5df109c7fb19",
        "instancias": 10,
        "nota": "10 de las 200 entradas, ejecutadas con el arreglo C.6 antes de relanzar.",
    },
    "c2": {
        "nombre": "H4 relanzada",
        "raiz": "campaign/h4-c2-e471a64",
        "carpeta": "analisis/c2_relanzada",
        "commit": "e471a64fc2724d6b955f2f20906d61c9b4755dad",
        "identidad": "ad3226aabf7b50cbcf3abea3a6e5acba7afbb3ab09f350a21e4f5df109c7fb19",
        "instancias": 200,
        "nota": "Campaña completa con el arreglo C.6 (tolerancia de inventario).",
    },
}


def identidad(state):
    """Hash de la identidad de código de un estado de fase, sin la entrada propia de la instancia."""
    def strip(x):
        return {k: strip(v) for k, v in x.items() if k != "input"} if isinstance(x, dict) else x
    return hashlib.sha256(json.dumps(strip(state["identity"]), sort_keys=True).encode()).hexdigest()


@dataclass(frozen=True)
class Campana:
    id: str
    nombre: str
    raiz: Path
    carpeta: Path
    commit: str
    identidad: str

    @property
    def instancias(self):
        return self.raiz / "instances"

    @property
    def consolidado(self):
        return self.carpeta / "consolidado"

    @property
    def out(self):
        return self.carpeta / "out"

    def sello(self):
        return {"campana": self.id, "nombre": self.nombre, "raiz": str(self.raiz.relative_to(ROOT)),
                "commit": self.commit, "identidad_codigo": self.identidad}

    def tabla(self, nombre, **kwargs):
        """Tabla consolidada `nombre`.csv (o .csv.gz si se comprimió para git)."""
        for suf in (".csv", ".csv.gz"):
            p = self.consolidado / f"{nombre}{suf}"
            if p.exists():
                return pd.read_csv(p, **kwargs)
        raise FileNotFoundError(f"{self.id}: no existe {self.consolidado}/{nombre}.csv[.gz]")

    def escribir_json(self, nombre, objeto, fuentes=(), **kwargs):
        """Escribe en out/ con el sello de la campaña; `fuentes` sella otras campañas leídas."""
        self.out.mkdir(parents=True, exist_ok=True)
        sello = {"_campana": self.sello()}
        if fuentes:
            sello["_fuentes"] = [f.sello() for f in fuentes]
        payload = {**sello, **objeto} if isinstance(objeto, dict) else {**sello, "datos": objeto}
        (self.out / nombre).write_text(json.dumps(payload, indent=kwargs.pop("indent", 2), **kwargs))


def abrir(cid, verificar_datos=True):
    if cid not in CAMPANAS:
        raise SystemExit(f"Campaña desconocida {cid!r}; opciones: {', '.join(CAMPANAS)}")
    c = CAMPANAS[cid]
    camp = Campana(cid, c["nombre"], ROOT / c["raiz"], ROOT / c["carpeta"], c["commit"], c["identidad"])
    if verificar_datos:
        if not camp.instancias.is_dir():
            raise SystemExit(f"{cid}: no existe la raíz de datos {camp.raiz}")
        vistos, ajenos = 0, []
        for d in sorted(camp.instancias.iterdir()):
            for fase in ("is", "validation", "oos"):
                p = d / "state" / f"{fase}-all.json"
                if p.exists():
                    vistos += 1
                    if identidad(json.loads(p.read_text())) != camp.identidad:
                        ajenos.append(f"{d.name}/{fase}")
        if not vistos or ajenos:
            raise SystemExit(f"{cid}: identidad de código distinta de la registrada en "
                             f"{len(ajenos)} estados (p. ej. {ajenos[:3]}) o sin estados")
    return camp


def argumentos(descripcion, opciones=None):
    """Exige --campana; no hay valor por defecto."""
    p = argparse.ArgumentParser(description=descripcion)
    p.add_argument("--campana", required=True, choices=opciones or list(CAMPANAS))
    return abrir(p.parse_args().campana)
