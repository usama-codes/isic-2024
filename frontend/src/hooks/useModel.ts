"use client";
import { useState, useEffect } from "react";
import * as tf from "@tensorflow/tfjs";

const SIZE = 224;

/**
 * Matches training: the central square, resized to 224, as RGB from 0 to 255.
 * Do not divide by 255 or reorder the channels; the model rescales its own input.
 */
function toModelInput(image: HTMLImageElement): tf.Tensor4D {
  const side = Math.min(image.naturalWidth, image.naturalHeight);
  const canvas = document.createElement("canvas");
  canvas.width = SIZE;
  canvas.height = SIZE;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("Canvas is not available");
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(
    image,
    (image.naturalWidth - side) / 2,
    (image.naturalHeight - side) / 2,
    side,
    side,
    0,
    0,
    SIZE,
    SIZE,
  );
  return tf.browser.fromPixels(canvas).toFloat().expandDims(0) as tf.Tensor4D;
}

export function useModel() {
  const [model, setModel] = useState<tf.GraphModel | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const loadModel = async () => {
      try {
        setLoading(true);
        // Ensure tfjs is ready and try to use WebGL for hardware acceleration
        await tf.ready();
        if (tf.findBackend('webgl')) {
          await tf.setBackend('webgl');
        }
        
        // Load the graph model from public folder
        const loadedModel = await tf.loadGraphModel("/models/model_v2/model.json");
        setModel(loadedModel);
        setError(null);
      } catch (err: unknown) {
        console.error("Failed to load model", err);
        const errorMessage = err instanceof Error ? err.message : "Failed to load model";
        setError(errorMessage);
      } finally {
        setLoading(false);
      }
    };
    loadModel();
  }, []);

  const predict = async (imageElement: HTMLImageElement): Promise<number | null> => {
    if (!model) return null;

    try {
      // Let the loading animation paint before inference blocks the main thread.
      await new Promise((resolve) => setTimeout(resolve, 50));

      const tensor = tf.tidy(() => toModelInput(imageElement));
      const prediction = model.predict(tensor) as tf.Tensor;
      const [score] = await prediction.data();

      tensor.dispose();
      prediction.dispose();

      return score;
    } catch (err) {
      console.error("Prediction error:", err);
      return null;
    }
  };

  return { model, loading, error, predict };
}
