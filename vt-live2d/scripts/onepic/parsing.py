"""Local 19-region inference adapter for the See-through SAM-HQ checkpoint.

Uses the installed Segment Anything package for ViT-H and the two-way
transformer. Only tensor data is consumed; no hub code or pickle imports.
See references/onepic.md for model sources and licensing.
"""

import numpy as np
import torch
from torch.nn import functional as F

from .moc import require

REGIONS = (
    "hair",
    "headwear",
    "face",
    "eyes",
    "eyewear",
    "ears",
    "earwear",
    "nose",
    "mouth",
    "neck",
    "neckwear",
    "topwear",
    "handwear",
    "bottomwear",
    "legwear",
    "footwear",
    "tail",
    "wings",
    "objects",
)


class Parser:
    @torch.inference_mode()
    def __init__(self, path, device):
        from segment_anything import sam_model_registry

        self.device = torch.device(device)
        self.precision = torch.float32
        if self.device.type == "cuda":
            self.precision = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
        # Build shapes without allocating random initial parameters.
        with torch.device("meta"):
            sam = sam_model_registry["vit_h"]()
        weights = torch.load(path, weights_only=True, mmap=True, map_location="cpu")
        self.encoder = sam.image_encoder
        self.prompt = sam.prompt_encoder
        self.decoder = sam.mask_decoder
        del self.decoder.output_hypernetworks_mlps

        def restore(block, prefix, dtype=torch.float32):
            state = {
                key: weights.pop(prefix + key).to(device=self.device, dtype=dtype)
                for key in block.state_dict()
            }
            block.load_state_dict(state, strict=True, assign=True)
            block.eval()

        restore(self.encoder, "img_adapter.sam_img_encoder.", self.precision)
        restore(self.prompt, "prompt_adapter.sam_prompt_encoder.")
        restore(self.decoder, "mask_adapter.sam_mask_decoder.")
        self.extras = {
            k.removeprefix("mask_adapter."): v.to(device=self.device, dtype=torch.float32)
            for k, v in weights.items()
        }
        self.extra_token = self.extras["sam_mask_decoder.hf_token.weight"]
        self.classifiers = {}
        for name in ("output_hypernetworks_mlps", "hf_mlps"):
            stages = []
            for level in range(3):

                def stack(suffix, name=name, level=level):
                    return torch.stack(
                        [self.extras[f"{name}.{i}.layers.{level}.{suffix}"] for i in range(len(REGIONS))]
                    )

                stages.append((stack("weight"), stack("bias")))
            self.classifiers[name] = stages

    def _weights(self, token, name):
        x = token.expand(len(REGIONS), -1)
        for i, (w, b) in enumerate(self.classifiers[name]):
            x = torch.bmm(w, x.unsqueeze(2)).squeeze(2) + b
            if i != 2:
                x = F.relu(x)
        return x

    def _refine(self, name, x):
        prefix = "sam_mask_decoder." + name + "."

        def args(i):
            return [self.extras[f"{prefix}{i}.{k}"] for k in ("weight", "bias")]

        def conv(vec, i):
            if name == "embedding_maskfeature":
                return F.conv2d(vec, *args(i), padding=1)
            return F.conv_transpose2d(vec, *args(i), stride=2)

        x = conv(x, 0)
        x = F.layer_norm(x.movedim(1, -1), (x.shape[1],), *args(1), eps=1e-6)
        return conv(F.gelu(x.movedim(-1, 1)), 3)

    @torch.inference_mode()
    def __call__(self, rgb):
        h, w = rgb.shape[:2]
        nh, nw = (round(v * 1024 / max(w, h)) for v in (h, w))
        left, t = (1024 - nw) // 2, (1024 - nh) // 2
        x = torch.as_tensor(np.ascontiguousarray(rgb), device=self.device).permute(2, 0, 1)[None].float()
        x = F.interpolate(x, size=(nh, nw), mode="bilinear", align_corners=False, antialias=True)
        x = F.pad(x, (left, 1024 - nw - left, t, 1024 - nh - t))
        x = (x - x.new_tensor([123.675, 116.28, 103.53])[None, :, None, None]) / x.new_tensor(
            [58.395, 57.12, 57.375]
        )[None, :, None, None]
        x = self.encoder.patch_embed(x.to(self.precision)) + self.encoder.pos_embed
        for index, block in enumerate(self.encoder.blocks):
            x = block(x)
            if index == 7:
                detail = x.permute(0, 3, 1, 2).float()
        encoded = self.encoder.neck(x.permute(0, 3, 1, 2)).float()
        decoder = self.decoder
        prompts = torch.cat((decoder.iou_token.weight, decoder.mask_tokens.weight, self.extra_token))
        dense = encoded + self.prompt.no_mask_embed.weight.view(1, -1, 1, 1)
        states, pixels = decoder.transformer(dense, self.prompt.get_dense_pe(), prompts[None])
        coarse = decoder.output_upscaling(pixels.transpose(1, 2).reshape_as(encoded))
        fine = (
            self._refine("embedding_maskfeature", coarse)
            + self._refine("compress_vit_feat", detail)
            + self._refine("embedding_encoder", encoded)
        )
        # One shared prompt, separate coarse and contour predictions per label.
        scores = self._weights(states[0, 2], "output_hypernetworks_mlps") @ coarse.flatten(
            2
        ) + self._weights(states[0, 5], "hf_mlps") @ fine.flatten(2)
        scores = F.interpolate(
            scores.reshape(1, len(REGIONS), 256, 256),
            size=(1024, 1024),
            mode="bilinear",
            align_corners=False,
        )[0, :, t : t + nh, left : left + nw]
        result = scores.cpu().numpy()
        require(np.isfinite(result).all(), "Non-finite parsing results")
        return result
