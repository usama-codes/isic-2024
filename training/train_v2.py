"""Second Look v2 training, run as a Kaggle GPU script.

What changed from v1:
  * Splits are grouped by patient. v1 split by image, so one patient could be in
    both train and validation.
  * Pixels go in as RGB 0-255. EfficientNet rescales internally; v1 also divided
    by 255, which squashed every input to almost zero.
  * The threshold is chosen on validation for a sensitivity target, then checked
    once on a test set that nothing else touches.

Also audits v1 on v1's own validation split, fed RGB (as trained) and BGR (as the
website fed it).
"""
import time
T0 = time.time()


def log(*what):
    """Every step says when it happened, so a stuck run shows where it is stuck."""
    print(f"[{time.time() - T0:6.0f}s]", *what, flush=True)


log("started")
import glob, json, os, shutil, subprocess, sys

import h5py
import numpy as np
import pandas as pd
import tensorflow as tf
from sklearn.metrics import roc_auc_score, roc_curve
from sklearn.model_selection import StratifiedGroupKFold, train_test_split
from tensorflow.keras import applications, layers

log("libraries loaded, GPUs:", len(tf.config.list_physical_devices("GPU")))
SMOKE = False
SEED = 42
SIZE = 224
BATCH = 64
EPOCHS = 2 if SMOKE else 18
NEG_PER_EPOCH = 2000 if SMOKE else 24000
POS_PER_EPOCH = 500 if SMOKE else 6000
VAL_FOLDS = [1] if SMOKE else [1, 2, 3, 4]  # fold 0 is the test set
DEPLOY_FOLD = 1  # fixed before training, so it cannot be picked on test results
TARGET_SENSITIVITY = 0.90
OUT = "/kaggle/working"

tf.keras.utils.set_random_seed(SEED)
tf.keras.mixed_precision.set_global_policy("mixed_float16")
AUTO = tf.data.AUTOTUNE
results = {"target_sensitivity": TARGET_SENSITIVITY, "smoke": SMOKE}


def save_results():
    with open(f"{OUT}/results.json", "w") as f:
        json.dump(results, f, indent=2)


# ---------------------------------------------------------------- data
# No recursive search here: the input also holds 401,059 loose images on a slow drive,
# and walking through them takes from minutes to over an hour.
root = os.path.dirname((glob.glob("/kaggle/input/*/train-metadata.csv")
                        + glob.glob("/kaggle/input/competitions/*/train-metadata.csv"))[0])
log("data at", root)
meta = pd.read_csv(f"{root}/train-metadata.csv", low_memory=False)
y = meta["target"].to_numpy().astype("int32")
patients = meta["patient_id"].to_numpy()
# The input drive is slow at 400,000 small reads, so read from a local copy.
log("copying images")
shutil.copyfile(f"{root}/train-image.hdf5", "/tmp/train-image.hdf5")
log("copied, reading")
with h5py.File("/tmp/train-image.hdf5", "r") as h:
    jpegs = [bytes(h[i][()]) for i in meta["isic_id"]]
with tf.device("/CPU:0"):
    JPEGS = tf.constant(jpegs)
del jpegs
log("images", len(y), "malignant", y.sum(), "patients", len(set(patients)))


def load(i):
    img = tf.io.decode_jpeg(tf.gather(JPEGS, i), channels=3)
    img = tf.image.resize(img, (SIZE, SIZE))  # bilinear, half-pixel centres
    img.set_shape((SIZE, SIZE, 3))
    return img  # RGB float32, 0-255


def augment(img):
    img = tf.image.random_flip_left_right(img)
    img = tf.image.random_flip_up_down(img)
    img = tf.image.rot90(img, tf.random.uniform([], 0, 4, tf.int32))
    crop = tf.cast(tf.random.uniform([], 0.8, 1.0) * SIZE, tf.int32)
    img = tf.image.resize(tf.image.random_crop(img, (crop, crop, 3)), (SIZE, SIZE))
    img = img / 255.0
    img = tf.image.random_brightness(img, 0.15)
    img = tf.image.random_contrast(img, 0.8, 1.2)
    img = tf.image.random_saturation(img, 0.8, 1.2)
    img = tf.image.random_hue(img, 0.02)
    return tf.clip_by_value(img, 0.0, 1.0) * 255.0


def eval_ds(idx, fn=lambda x: x):
    return (tf.data.Dataset.from_tensor_slices(idx)
            .map(lambda i: fn(load(i)), num_parallel_calls=AUTO).batch(256).prefetch(AUTO))


def predict(model, idx, fn=lambda x: x):
    return model.predict(eval_ds(idx, fn), verbose=0).astype("float32").ravel()


def epoch_ds(train_idx, rng):
    pos, neg = train_idx[y[train_idx] == 1], train_idx[y[train_idx] == 0]
    idx = np.concatenate([rng.choice(neg, NEG_PER_EPOCH, replace=False),
                          rng.choice(pos, POS_PER_EPOCH, replace=True)])
    rng.shuffle(idx)
    return (tf.data.Dataset.from_tensor_slices((idx, y[idx].astype("float32")))
            .map(lambda i, t: (augment(load(i)), t), num_parallel_calls=AUTO)
            .batch(BATCH, drop_remainder=True).prefetch(AUTO))


# ---------------------------------------------------------------- metrics
def at_threshold(t, p, thr):
    flag = p >= thr
    tp, fn = int((flag & (t == 1)).sum()), int((~flag & (t == 1)).sum())
    fp, tn = int((flag & (t == 0)).sum()), int((~flag & (t == 0)).sum())
    return {"threshold": float(thr), "tp": tp, "fn": fn, "fp": fp, "tn": tn,
            "sensitivity": tp / max(tp + fn, 1), "specificity": tn / max(tn + fp, 1),
            "precision": tp / max(tp + fp, 1)}


def threshold_for(t, p, sens):
    """Highest threshold that still catches `sens` of the malignant cases."""
    pos = np.sort(p[t == 1])[::-1]
    return float(pos[int(np.ceil(sens * len(pos))) - 1])


def pauc80(t, p):
    """ISIC 2024 metric: area under the ROC above 80% sensitivity (max 0.2)."""
    fpr, tpr, _ = roc_curve(t, p)
    grid = np.linspace(0, 1, 20001)
    return float(np.trapezoid(np.clip(np.interp(grid, fpr, tpr) - 0.8, 0, None), grid))


def patient_bootstrap(t, p, thr, groups, n=1000):
    rng = np.random.default_rng(0)
    codes, uniq = pd.factorize(groups)
    rows = [np.flatnonzero(codes == c) for c in range(len(uniq))]
    out = []
    for _ in range(n):
        idx = np.concatenate([rows[c] for c in rng.integers(0, len(uniq), len(uniq))])
        if y_sum := t[idx].sum():
            m = at_threshold(t[idx], p[idx], thr)
            out.append((roc_auc_score(t[idx], p[idx]), m["sensitivity"], m["specificity"]))
    lo, hi = np.percentile(np.array(out), [2.5, 97.5], axis=0)
    return {k: [float(a), float(b)] for k, a, b in zip(("auc", "sensitivity", "specificity"), lo, hi)}


# ---------------------------------------------------------------- v1 audit
def audit_v1():
    log("auditing v1")
    subprocess.run(["git", "clone", "-q", "--depth", "1",
                    "https://github.com/usama-codes/isic-2024.git", "/tmp/v1"], check=True)
    v1 = tf.saved_model.load("/tmp/v1/models/saved_model").signatures["serving_default"]
    name = list(v1.structured_input_signature[1])[0]

    def run(idx, fn):
        return np.concatenate([list(v1(**{name: b}).values())[0].numpy().ravel()
                               for b in eval_ds(idx, fn)])

    tr, va = train_test_split(np.arange(len(y)), test_size=0.2, stratify=y, random_state=42)
    seen = set(patients[tr])
    mal = va[y[va] == 1]
    audit = {"val_images": len(va), "val_malignant": int(y[va].sum()),
             "val_images_with_patient_in_train": float(np.mean([p in seen for p in patients[va]])),
             "malignant_with_patient_in_train": float(np.mean([p in seen for p in patients[mal]]))}
    if SMOKE:
        va = np.concatenate([mal, va[y[va] == 0][:2000]])
    for label, fn in (("rgb_as_trained", lambda x: x / 255.0),
                      ("bgr_as_deployed", lambda x: x[..., ::-1] / 255.0)):
        p = run(va, fn)
        log("v1 scored", label)
        audit[label] = {"auc": float(roc_auc_score(y[va], p)), "pauc80": pauc80(y[va], p),
                        **at_threshold(y[va], p, 0.6685166)}
    return audit


try:
    results["v1_audit"] = audit_v1()
except Exception as e:  # the audit must not cost us the training run
    results["v1_audit"] = {"error": repr(e)}
print(json.dumps(results["v1_audit"], indent=2), flush=True)
save_results()

# ---------------------------------------------------------------- v2 training
folds = np.zeros(len(y), int)
for f, (_, idx) in enumerate(StratifiedGroupKFold(5, shuffle=True, random_state=SEED)
                             .split(np.zeros(len(y)), y, patients)):
    folds[idx] = f
test = np.flatnonzero(folds == 0)
assert not set(patients[test]) & set(patients[folds != 0])
results["folds"] = [{"images": int((folds == f).sum()), "malignant": int(y[folds == f].sum()),
                     "patients": len(set(patients[folds == f]))} for f in range(5)]
print(results["folds"], flush=True)


def build():
    base = applications.EfficientNetB0(weights="imagenet", include_top=False,
                                       input_shape=(SIZE, SIZE, 3))
    x = layers.GlobalAveragePooling2D()(base.output)
    x = layers.Dropout(0.4)(x)
    out = layers.Dense(1, activation="sigmoid", dtype="float32")(x)
    return tf.keras.Model(base.input, out), base


def compile_(model, lr):
    model.compile(tf.keras.optimizers.AdamW(lr, weight_decay=1e-4), "binary_crossentropy")


def train(fold):
    tf.keras.backend.clear_session()
    rng = np.random.default_rng(SEED + fold)
    tr = np.flatnonzero((folds != 0) & (folds != fold))
    va = np.flatnonzero(folds == fold)
    # Quick check each epoch on every malignant case and a fixed sample of benign ones.
    quick = np.concatenate([va[y[va] == 1], np.random.default_rng(1).choice(va[y[va] == 0], 15000, replace=False)])
    log("training fold", fold)
    model, base = build()
    base.trainable = False
    compile_(model, 1e-3)
    model.fit(epoch_ds(tr, rng), epochs=1, verbose=2)
    base.trainable = True
    for l in base.layers:
        if isinstance(l, layers.BatchNormalization):
            l.trainable = False
    steps = EPOCHS * ((NEG_PER_EPOCH + POS_PER_EPOCH) // BATCH)
    compile_(model, tf.keras.optimizers.schedules.CosineDecay(
        1e-6, steps - steps // 12, alpha=0.02, warmup_target=3e-4, warmup_steps=steps // 12))
    best, path, history = -1.0, f"{OUT}/fold{fold}.weights.h5", []
    for e in range(EPOCHS):
        t0 = time.time()
        h = model.fit(epoch_ds(tr, rng), epochs=1, verbose=0)
        p = predict(model, quick)
        auc = float(roc_auc_score(y[quick], p))
        history.append({"epoch": e, "loss": h.history["loss"][0], "val_auc": auc, "val_pauc80": pauc80(y[quick], p)})
        log("fold", fold, history[-1], f"epoch took {time.time() - t0:.0f}s")
        if auc > best:
            best = auc
            model.save_weights(path)
    model.load_weights(path)
    return model, va, history


test_preds, fold_results = [], []
for fold in VAL_FOLDS:
    model, va, history = train(fold)
    log("scoring validation and test")
    pv, pt = predict(model, va), predict(model, test)
    thr = threshold_for(y[va], pv, TARGET_SENSITIVITY)
    test_preds.append(pt)
    fold_results.append({"fold": fold, "val_auc": float(roc_auc_score(y[va], pv)),
                         "val_pauc80": pauc80(y[va], pv), "val": at_threshold(y[va], pv, thr),
                         "test_auc": float(roc_auc_score(y[test], pt)), "test_pauc80": pauc80(y[test], pt),
                         "test": at_threshold(y[test], pt, thr), "log": history})
    results["v2_folds"] = fold_results
    np.savez_compressed(f"{OUT}/preds_fold{fold}.npz", va=va, pv=pv, test=test, pt=pt,
                        y_va=y[va], y_test=y[test])
    if fold == DEPLOY_FOLD:
        results["deployed"] = {**{k: fold_results[-1][k] for k in ("val_auc", "val", "test_auc", "test_pauc80", "test")},
                               "test_ci95": patient_bootstrap(y[test], pt, thr, patients[test], 50 if SMOKE else 1000)}
        # float32 copy for export
        tf.keras.mixed_precision.set_global_policy("float32")
        clean, _ = build()
        clean.set_weights(model.get_weights())
        clean.save(f"{OUT}/second_look_v2.keras")
        clean.export(f"{OUT}/saved_model")
        # Reference images and scores, to prove the browser gives the same answers.
        ref = np.concatenate([test[y[test] == 1][:10], test[y[test] == 0][:10]])
        os.makedirs(f"{OUT}/parity", exist_ok=True)
        for i in ref:
            tf.io.write_file(f"{OUT}/parity/{meta.isic_id[i]}.jpg", JPEGS[i])
        rp = predict(clean, ref)
        json.dump([{"id": meta.isic_id[i], "target": int(y[i]), "score": float(s)} for i, s in zip(ref, rp)],
                  open(f"{OUT}/parity/scores.json", "w"), indent=1)
        tf.keras.mixed_precision.set_global_policy("mixed_float16")
    save_results()
    print(json.dumps({k: v for k, v in fold_results[-1].items() if k != "log"}, indent=2), flush=True)

ens = np.mean(test_preds, axis=0)
results["ensemble_test"] = {"auc": float(roc_auc_score(y[test], ens)), "pauc80": pauc80(y[test], ens)}
save_results()

# ---------------------------------------------------------------- TF.js export
log("exporting for the browser")
try:
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--no-deps",
                    "tensorflowjs==4.22.0", "tensorflow_hub", "tf_keras"], check=True)
    os.makedirs("/tmp/stub/tensorflow_decision_forests", exist_ok=True)
    open("/tmp/stub/tensorflow_decision_forests/__init__.py", "w").close()
    code = ("import tensorflowjs as t; t.converters.convert_tf_saved_model("
            f"'{OUT}/saved_model','{OUT}/model_v2',quantization_dtype_map={{'float16':'*'}})")
    subprocess.run([sys.executable, "-c", code], check=True, env={**os.environ, "PYTHONPATH": "/tmp/stub"})
    results["tfjs"] = "ok"
except Exception as e:
    results["tfjs"] = repr(e)
save_results()
log("done", results["tfjs"], results.get("deployed"))
