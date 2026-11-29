def train_core(x, y):
    from sklearn.ensemble import RandomForestRegressor
    return RandomForestRegressor(n_estimators=49, min_samples_leaf=4, max_depth=7,
                                 random_state=42, n_jobs=1).fit(x, y)

def model_value(model, x, ref):
    import numpy as np
    return float(np.quantile([tree.predict(x)[0] for tree in model.estimators_], .66))
