# -*- coding: utf-8 -*-
"""TransNetV2 ONNX interface compatibility patching."""

from __future__ import annotations


class VideoCopywritingSceneHwaccelTransnetPatchMixin:
    def patch_video_copywriting_transnetv2_detector_runtime(self, detector):
        predictor = getattr(detector, "predictor", None)
        session = getattr(predictor, "session", None)
        if predictor is None or session is None:
            return ""
        try:
            input_meta = list(session.get_inputs() or [])[0]
            output_meta = list(session.get_outputs() or [])
        except Exception as error:
            raise RuntimeError(f"无法读取 TransNetV2 ONNX 接口：{error}") from error
        input_name = str(getattr(input_meta, "name", "") or "input")
        input_type = str(getattr(input_meta, "type", "") or "")
        input_shape = list(getattr(input_meta, "shape", []) or [])
        output_names = [str(getattr(item, "name", "") or "") for item in output_meta]
        output_names = [name for name in output_names if name]
        output_name = "output" if "output" in output_names else (output_names[0] if output_names else None)
        fixed_batch = None
        if input_shape:
            try:
                fixed_batch = int(input_shape[0])
            except (TypeError, ValueError):
                fixed_batch = None

        def normalize_pixels(pixels):
            import numpy as np
            pixels = np.asarray(pixels)
            if pixels.ndim == 4:
                pixels = np.expand_dims(pixels, axis=0)
            if "float16" in input_type:
                return pixels.astype(np.float16, copy=False)
            if "float" in input_type:
                return pixels.astype(np.float32, copy=False)
            if "uint8" in input_type:
                return pixels.astype(np.uint8, copy=False)
            return pixels

        def run_model(pixels):
            import numpy as np
            pixels = normalize_pixels(pixels)
            request_outputs = [output_name] if output_name else None
            if fixed_batch == 1 and pixels.ndim >= 1 and pixels.shape[0] > 1:
                parts = []
                for index in range(pixels.shape[0]):
                    part = session.run(request_outputs, {input_name: pixels[index : index + 1]})[0]
                    parts.append(np.asarray(part))
                return np.concatenate(parts, axis=0)
            return np.asarray(session.run(request_outputs, {input_name: pixels})[0])

        def compatible_inference(pixels, frame_times):
            import numpy as np
            pred = run_model(pixels)
            if pred.ndim == 2:
                pred = np.expand_dims(pred, axis=-1)
            frame_times = np.asarray(frame_times)
            cuts = []
            batch_count = min(pred.shape[0], frame_times.shape[0])
            for index in range(batch_count):
                cuts.extend(predictor.det.push(pred[index, 25:75, 0], frame_times[index, 25:75]))
            return cuts

        predictor._inference = compatible_inference
        shape_text = ",".join(str(item) for item in input_shape) if input_shape else "dynamic"
        output_text = output_name or "default"
        return f"{input_name}:{input_type}[{shape_text}] -> {output_text}"
