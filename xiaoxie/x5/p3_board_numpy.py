"""X5: python3 p3_board_numpy.py p3_svm_params.npz (offline self-test)."""
import sys
import numpy as np


def predict(p, raw):
    x = np.atleast_2d(np.asarray(raw, dtype=np.float64))
    if x.ndim != 2 or x.shape[1] != 8 or not np.isfinite(x).all():
        raise ValueError('Expected finite raw event features, shape (N,8)')
    z = (x - p['mean']) / p['scale']
    k = np.exp(-float(p['gamma']) * ((z[:, None, :] - p['support_vectors'][None, :, :])**2).sum(axis=2))
    bounds = np.r_[0, np.cumsum(p['n_support'])]; votes = np.zeros((len(z), 3), dtype=int)
    for t,(i,j) in enumerate(((0,1),(0,2),(1,2))):
        a,b = slice(bounds[i],bounds[i+1]), slice(bounds[j],bounds[j+1])
        v = k[:,a] @ p['dual_coef'][j-1,a] + k[:,b] @ p['dual_coef'][i,b] + p['intercept'][t]
        votes[:,i] += v > 0; votes[:,j] += v <= 0
    return p['classes'][np.argmax(votes, axis=1)]

if __name__ == '__main__':
    with np.load(sys.argv[1],allow_pickle=False) as p:
        got = predict(p,p['check_x']); np.testing.assert_array_equal(got,p['check_y']); print('PASS: %d/%d sklearn predictions matched' % (len(got),len(got)))
