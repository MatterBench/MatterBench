"""Numerical backend for offline installations lacking ASE. Supports P1 and explicit symmetry."""
import itertools
import re
import shlex
from fractions import Fraction
from types import SimpleNamespace

import numpy as np
from scipy.spatial import cKDTree

Z = dict(H=1, C=6, N=7, F=9, Cl=17, Br=35, I=53, Pb=82)
# Only H-N and H-C pairs use these radii in the native evaluator.
covalent_radii = np.zeros(83)
covalent_radii[[1, 6, 7]] = [0.31, 0.76, 0.71]


class Atoms:
    def __init__(self, symbols, scaled_positions, cell, pbc=True):
        self.symbols = np.array(symbols)
        self.numbers = np.array([Z[x] for x in symbols])
        self.cell = SimpleNamespace(array=cell)
        self.positions = scaled_positions @ cell

    def __len__(self):
        return len(self.numbers)

    def __getitem__(self, idx):
        return Atoms(self.symbols[idx], self.positions[idx] @ np.linalg.inv(self.cell.array), self.cell.array)

    def get_chemical_symbols(self):
        return list(self.symbols)

    def get_scaled_positions(self):
        return (self.positions @ np.linalg.inv(self.cell.array)) % 1.0 % 1.0

    def set_cell(self, cell, scale_atoms=False):
        self.cell.array = cell

    def wrap(self):
        self.positions = self.get_scaled_positions() @ self.cell.array


def neighbor_list(fields, atoms, cutoff):
    cell, pos, z = atoms.cell.array, atoms.positions, atoms.numbers
    pairs = isinstance(cutoff, dict)
    radius = max(cutoff.values()) if pairs else cutoff
    limits = np.zeros((83, 83)) + (0 if pairs else cutoff)
    if pairs:
        for (a, b), r in cutoff.items():
            limits[Z[a], Z[b]] = limits[Z[b], Z[a]] = r
    bounds = np.ceil(radius * np.linalg.norm(np.linalg.inv(cell), axis=0)).astype(int)
    tree = cKDTree(pos)
    rows = []
    for shift in itertools.product(*(range(-n, n + 1) for n in bounds)):
        translated = pos + np.array(shift) @ cell
        ij = tree.sparse_distance_matrix(cKDTree(translated), radius, output_type='coo_matrix')
        i, j = ij.row, ij.col
        use = ij.data < limits[z[i], z[j]]
        if not any(shift):
            use &= i != j
        if use.any():
            rows.append(np.column_stack((i[use], j[use], np.tile(shift, (use.sum(), 1)))))
    data = np.vstack(rows) if rows else np.empty((0, 5), int)
    data = data[np.argsort(data[:, 0], kind='stable')]
    i, j, S = data[:, 0], data[:, 1], data[:, 2:]
    D = pos[j] - pos[i] + S @ cell
    values = dict(i=i, j=j, S=S, D=D, d=np.linalg.norm(D, axis=1))
    return tuple(values[k] for k in fields)


def parse_sitesym(ops):
    matrices = np.zeros((len(ops), 3, 3), int)
    offsets = np.zeros((len(ops), 3))
    for i, op in enumerate(ops):
        for j, expr in enumerate(op.lower().replace(' ', '').split(',')):
            for term in re.findall(r'[+-]?[^+-]+', expr):
                if term[-1] in 'xyz':
                    if term[:-1] not in ('', '+', '-'):
                        raise ValueError('unsupported rotation')
                    matrices[i, j, 'xyz'.index(term[-1])] += -1 if term.startswith('-') else 1
                else:
                    offsets[i, j] += float(Fraction(term))
    return matrices, offsets


class Block(dict):
    def _get_sitesym(self):
        for key in ('_space_group_symop_operation_xyz', '_symmetry_equiv_pos_as_xyz'):
            if key in self:
                return self[key] if isinstance(self[key], list) else [self[key]]
        number = self.get('_space_group_it_number', self.get('_symmetry_int_tables_number', '1'))
        name = self.get('_space_group_name_h-m_alt', self.get('_symmetry_space_group_name_h-m', 'P1'))
        if str(number) == '1' and name.upper().replace(' ', '') == 'P1':
            return ['x,y,z']

    def _get_symbols_with_deuterium(self):
        labels = self.get('_atom_site_type_symbol', self.get('_atom_site_label'))
        return [re.match('[A-Z][a-z]?', x).group() for x in labels]

    def get_cell(self):
        a, b, c = (float(self['_cell_length_'+k]) for k in 'abc')
        al, be, ga = np.radians([float(self['_cell_angle_'+k]) for k in ('alpha','beta','gamma')])
        x = np.cos(be)
        y = (np.cos(al) - x*np.cos(ga)) / np.sin(ga)
        cell = np.array([[a, 0, 0], [b*np.cos(ga), b*np.sin(ga), 0],
                         [c*x, c*y, c*np.sqrt(1-x*x-y*y)]])
        cell[np.abs(cell) < 1e-14] = 0
        return SimpleNamespace(array=cell)


def parse_cif(stream, reader):
    tokens = shlex.split(stream.read().decode('latin1'), comments=True)
    tokens = [re.sub(r'(?<=\d)\(\d+\)$', '', t) for t in tokens]
    block = None
    i = 0
    while i < len(tokens):
        key = tokens[i].lower()
        i += 1
        if key.startswith('data_'):
            if block is not None:
                yield block
            block = Block()
        elif key == 'loop_':
            keys = []
            while i < len(tokens) and tokens[i].startswith('_'):
                keys.append(tokens[i].lower())
                i += 1
            start = i
            while i < len(tokens) and not tokens[i].lower().startswith(('_','loop_','data_','stop_')):
                i += 1
            if not keys or (i-start) % len(keys):
                raise ValueError('invalid loop')
            for n, k in enumerate(keys):
                if k in block:
                    raise ValueError('duplicate column')
                block[k] = tokens[start+n:i:len(keys)]
        elif key.startswith('_'):
            if key in block:
                raise ValueError('duplicate tag')
            block[key] = tokens[i]
            i += 1
        elif key != 'stop_':
            raise ValueError('unexpected token')
    if block is not None:
        yield block
