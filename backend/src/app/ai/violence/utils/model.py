from collections.abc import Mapping
from pathlib import Path

import torch
from torch import nn

from app.core.exceptions import VideoProcessingError
from app.core.messages import AIModerationMessage


class ResNetBasicStem(nn.Module):
    def __init__(
        self,
        conv: nn.Module,
        norm: nn.Module,
        activation: nn.Module,
        pool: nn.Module,
    ) -> None:
        super().__init__()
        self.conv = conv
        self.norm = norm
        self.activation = activation
        self.pool = pool

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = self.conv(x)
        if self.norm is not None:
            x = self.norm(x)
        if self.activation is not None:
            x = self.activation(x)
        if self.pool is not None:
            x = self.pool(x)
        return x


class FuseFastToSlow(nn.Module):
    def __init__(
        self,
        conv_fast_to_slow: nn.Module,
        norm: nn.Module | None = None,
        activation: nn.Module | None = None,
    ) -> None:
        super().__init__()
        self.conv_fast_to_slow = conv_fast_to_slow
        self.norm = norm
        self.activation = activation

    def forward(self, x: list[torch.Tensor]) -> list[torch.Tensor]:
        slow, fast = x
        fused = self.conv_fast_to_slow(fast)
        if self.norm is not None:
            fused = self.norm(fused)
        if self.activation is not None:
            fused = self.activation(fused)
        return [torch.cat((slow, fused), dim=1), fast]


class MultiPathWayWithFuse(nn.Module):
    def __init__(
        self,
        multipathway_blocks: nn.ModuleList,
        multipathway_fusion: nn.Module | None,
        inplace: bool = True,
    ) -> None:
        super().__init__()
        self.multipathway_blocks = multipathway_blocks
        self.multipathway_fusion = multipathway_fusion
        self.inplace = inplace

    def forward(self, x: list[torch.Tensor]) -> list[torch.Tensor]:
        x_out = x if self.inplace else list(x)
        for pathway_idx, block in enumerate(self.multipathway_blocks):
            x_out[pathway_idx] = block(x[pathway_idx])
        if self.multipathway_fusion is not None:
            x_out = self.multipathway_fusion(x_out)
        return x_out


class BottleneckBlock(nn.Module):
    def __init__(
        self,
        conv_a: nn.Module,
        norm_a: nn.Module,
        act_a: nn.Module,
        conv_b: nn.Module,
        norm_b: nn.Module,
        act_b: nn.Module,
        conv_c: nn.Module,
        norm_c: nn.Module,
    ) -> None:
        super().__init__()
        self.conv_a = conv_a
        self.norm_a = norm_a
        self.act_a = act_a
        self.conv_b = conv_b
        self.norm_b = norm_b
        self.act_b = act_b
        self.conv_c = conv_c
        self.norm_c = norm_c

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = self.conv_a(x)
        if self.norm_a is not None:
            x = self.norm_a(x)
        if self.act_a is not None:
            x = self.act_a(x)
        x = self.conv_b(x)
        if self.norm_b is not None:
            x = self.norm_b(x)
        if self.act_b is not None:
            x = self.act_b(x)
        x = self.conv_c(x)
        if self.norm_c is not None:
            x = self.norm_c(x)
        return x


class ResBlock(nn.Module):
    def __init__(
        self,
        branch1_conv: nn.Module | None,
        branch1_norm: nn.Module | None,
        branch2: nn.Module,
        activation: nn.Module | None,
    ) -> None:
        super().__init__()
        self.branch1_conv = branch1_conv
        self.branch1_norm = branch1_norm
        self.branch2 = branch2
        self.activation = activation

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        if self.branch1_conv is None:
            x = x + self.branch2(x)
        else:
            shortcut = self.branch1_conv(x)
            if self.branch1_norm is not None:
                shortcut = self.branch1_norm(shortcut)
            x = shortcut + self.branch2(x)
        if self.activation is not None:
            x = self.activation(x)
        return x


class ResStage(nn.Module):
    def __init__(self, res_blocks: nn.ModuleList) -> None:
        super().__init__()
        self.res_blocks = res_blocks

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        for res_block in self.res_blocks:
            x = res_block(x)
        return x


class PoolConcatPathway(nn.Module):
    def __init__(
        self,
        pool: nn.ModuleList,
        retain_list: bool = False,
        dim: int = 1,
    ) -> None:
        super().__init__()
        self.retain_list = retain_list
        self.pool = pool
        self.dim = dim

    def forward(self, x: list[torch.Tensor]) -> torch.Tensor | list[torch.Tensor]:
        output: list[torch.Tensor] = []
        for pathway_idx, pathway in enumerate(x):
            if self.pool[pathway_idx] is not None:
                pathway = self.pool[pathway_idx](pathway)
                x[pathway_idx] = pathway
            output.append(pathway)

        result = torch.cat(output, dim=self.dim)
        return [result] if self.retain_list else result


class ResNetBasicHead(nn.Module):
    def __init__(
        self,
        pool: nn.Module | None,
        dropout: nn.Module | None,
        proj: nn.Module,
        activation: nn.Module | None,
        output_pool: nn.Module | None,
    ) -> None:
        super().__init__()
        self.pool = pool
        self.dropout = dropout
        self.proj = proj
        self.activation = activation
        self.output_pool = output_pool

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        if self.pool is not None:
            x = self.pool(x)
        if self.dropout is not None:
            x = self.dropout(x)
        x = x.permute((0, 2, 3, 4, 1))
        x = self.proj(x)
        x = x.permute((0, 4, 1, 2, 3))
        if self.activation is not None:
            x = self.activation(x)
        if self.output_pool is not None:
            x = self.output_pool(x)
            x = x.view(x.shape[0], -1)
        return x


class Net(nn.Module):
    def __init__(self, blocks: nn.ModuleList) -> None:
        super().__init__()
        self.blocks = blocks

    def forward(self, x: list[torch.Tensor]) -> torch.Tensor:
        for block in self.blocks:
            x = block(x)
        return x


def _create_stem(
    in_channels: int,
    out_channels: int,
    conv_kernel_size: tuple[int, int, int],
) -> ResNetBasicStem:
    return ResNetBasicStem(
        conv=nn.Conv3d(
            in_channels=in_channels,
            out_channels=out_channels,
            kernel_size=conv_kernel_size,
            stride=(1, 2, 2),
            padding=tuple(size // 2 for size in conv_kernel_size),
            bias=False,
        ),
        norm=nn.BatchNorm3d(
            num_features=out_channels,
            eps=1e-5,
            momentum=0.1,
        ),
        activation=nn.ReLU(),
        pool=nn.MaxPool3d(
            kernel_size=(1, 3, 3),
            stride=(1, 2, 2),
            padding=(0, 1, 1),
        ),
    )


def _create_fusion(
    fusion_dim_in: int,
    stage_idx: int,
) -> nn.Module:
    if stage_idx > 3:
        return nn.Identity()

    conv_dim_in = fusion_dim_in // 8
    conv_dim_out = conv_dim_in * 2
    return FuseFastToSlow(
        conv_fast_to_slow=nn.Conv3d(
            in_channels=conv_dim_in,
            out_channels=conv_dim_out,
            kernel_size=(7, 1, 1),
            stride=(4, 1, 1),
            padding=(3, 0, 0),
            bias=False,
        ),
        norm=nn.BatchNorm3d(
            num_features=conv_dim_out,
            eps=1e-5,
            momentum=0.1,
        ),
        activation=nn.ReLU(),
    )


def _create_bottleneck(
    dim_in: int,
    dim_inner: int,
    dim_out: int,
    conv_a_kernel_size: tuple[int, int, int],
    conv_b_stride: tuple[int, int, int],
) -> BottleneckBlock:
    return BottleneckBlock(
        conv_a=nn.Conv3d(
            in_channels=dim_in,
            out_channels=dim_inner,
            kernel_size=conv_a_kernel_size,
            stride=(1, 1, 1),
            padding=tuple(size // 2 for size in conv_a_kernel_size),
            bias=False,
        ),
        norm_a=nn.BatchNorm3d(
            num_features=dim_inner,
            eps=1e-5,
            momentum=0.1,
        ),
        act_a=nn.ReLU(),
        conv_b=nn.Conv3d(
            in_channels=dim_inner,
            out_channels=dim_inner,
            kernel_size=(1, 3, 3),
            stride=conv_b_stride,
            padding=(0, 1, 1),
            bias=False,
        ),
        norm_b=nn.BatchNorm3d(
            num_features=dim_inner,
            eps=1e-5,
            momentum=0.1,
        ),
        act_b=nn.ReLU(),
        conv_c=nn.Conv3d(
            in_channels=dim_inner,
            out_channels=dim_out,
            kernel_size=(1, 1, 1),
            bias=False,
        ),
        norm_c=nn.BatchNorm3d(
            num_features=dim_out,
            eps=1e-5,
            momentum=0.1,
        ),
    )


def _create_res_block(
    dim_in: int,
    dim_inner: int,
    dim_out: int,
    conv_a_kernel_size: tuple[int, int, int],
    conv_b_stride: tuple[int, int, int],
) -> ResBlock:
    needs_projection = dim_in != dim_out or conv_b_stride != (1, 1, 1)
    branch1_conv = (
        nn.Conv3d(
            in_channels=dim_in,
            out_channels=dim_out,
            kernel_size=(1, 1, 1),
            stride=conv_b_stride,
            bias=False,
        )
        if needs_projection
        else None
    )
    branch1_norm = (
        nn.BatchNorm3d(
            num_features=dim_out,
            eps=1e-5,
            momentum=0.1,
        )
        if needs_projection
        else None
    )

    return ResBlock(
        branch1_conv=branch1_conv,
        branch1_norm=branch1_norm,
        branch2=_create_bottleneck(
            dim_in=dim_in,
            dim_inner=dim_inner,
            dim_out=dim_out,
            conv_a_kernel_size=conv_a_kernel_size,
            conv_b_stride=conv_b_stride,
        ),
        activation=nn.ReLU(),
    )


def _create_res_stage(
    depth: int,
    dim_in: int,
    dim_inner: int,
    dim_out: int,
    conv_a_kernel_size: tuple[int, int, int],
    spatial_stride: int,
) -> ResStage:
    res_blocks = nn.ModuleList()
    for block_idx in range(depth):
        res_blocks.append(
            _create_res_block(
                dim_in=dim_in if block_idx == 0 else dim_out,
                dim_inner=dim_inner,
                dim_out=dim_out,
                conv_a_kernel_size=conv_a_kernel_size,
                conv_b_stride=(
                    (1, spatial_stride, spatial_stride)
                    if block_idx == 0
                    else (1, 1, 1)
                ),
            )
        )
    return ResStage(res_blocks=res_blocks)


def build_slowfast_r50_violence(num_classes: int = 2) -> nn.Module:
    blocks = nn.ModuleList()
    stem_dims = (64, 8)
    stage_depths = (3, 4, 6, 3)
    stage_spatial_strides = (1, 2, 2, 2)
    slow_conv_a_kernels = (
        (1, 1, 1),
        (1, 1, 1),
        (3, 1, 1),
        (3, 1, 1),
    )

    stems = nn.ModuleList(
        [
            _create_stem(3, stem_dims[0], (1, 7, 7)),
            _create_stem(3, stem_dims[1], (5, 7, 7)),
        ]
    )
    blocks.append(
        MultiPathWayWithFuse(
            multipathway_blocks=stems,
            multipathway_fusion=_create_fusion(
                fusion_dim_in=stem_dims[0],
                stage_idx=0,
            ),
        )
    )

    stage_dim_in = stem_dims[0]
    stage_dim_out = stage_dim_in * 4
    for stage_idx, depth in enumerate(stage_depths):
        stage_blocks = nn.ModuleList(
            [
                _create_res_stage(
                    depth=depth,
                    dim_in=stage_dim_in + stage_dim_in * 2 // 8,
                    dim_inner=stage_dim_out // 4,
                    dim_out=stage_dim_out,
                    conv_a_kernel_size=slow_conv_a_kernels[stage_idx],
                    spatial_stride=stage_spatial_strides[stage_idx],
                ),
                _create_res_stage(
                    depth=depth,
                    dim_in=stage_dim_in // 8,
                    dim_inner=stage_dim_out // 4 // 8,
                    dim_out=stage_dim_out // 8,
                    conv_a_kernel_size=(3, 1, 1),
                    spatial_stride=stage_spatial_strides[stage_idx],
                ),
            ]
        )
        blocks.append(
            MultiPathWayWithFuse(
                multipathway_blocks=stage_blocks,
                multipathway_fusion=_create_fusion(
                    fusion_dim_in=stage_dim_out,
                    stage_idx=stage_idx + 1,
                ),
            )
        )
        stage_dim_in = stage_dim_out
        stage_dim_out *= 2

    blocks.append(
        PoolConcatPathway(
            pool=nn.ModuleList(
                [
                    nn.AvgPool3d(
                        kernel_size=(8, 7, 7),
                        stride=(1, 1, 1),
                        padding=(0, 0, 0),
                    ),
                    nn.AvgPool3d(
                        kernel_size=(32, 7, 7),
                        stride=(1, 1, 1),
                        padding=(0, 0, 0),
                    ),
                ]
            )
        )
    )

    head_in_features = stage_dim_in + stage_dim_in // 8
    blocks.append(
        ResNetBasicHead(
            pool=None,
            dropout=nn.Dropout(p=0.5),
            proj=nn.Linear(head_in_features, num_classes),
            activation=None,
            output_pool=nn.AdaptiveAvgPool3d(1),
        )
    )
    blocks[6].proj = nn.Sequential(
        nn.Dropout(p=0.5),
        nn.Linear(head_in_features, num_classes),
    )

    return Net(blocks=blocks)


def load_slowfast_checkpoint(
    model: nn.Module,
    checkpoint_path: str | Path,
    device: torch.device,
) -> None:
    checkpoint_file = Path(checkpoint_path)
    if not checkpoint_file.is_file():
        raise VideoProcessingError(
            AIModerationMessage.VIOLENCE_CHECKPOINT_NOT_FOUND.value.format(
                path=checkpoint_file,
            )
        )

    try:
        checkpoint = torch.load(
            checkpoint_file,
            map_location=device,
            weights_only=False,
        )
    except TypeError:
        try:
            checkpoint = torch.load(checkpoint_file, map_location=device)
        except Exception as exc:
            raise VideoProcessingError(
                AIModerationMessage.VIOLENCE_CHECKPOINT_LOAD_FAILED.value
            ) from exc
    except Exception as exc:
        raise VideoProcessingError(
            AIModerationMessage.VIOLENCE_CHECKPOINT_LOAD_FAILED.value
        ) from exc

    state_dict = (
        checkpoint["model_state_dict"]
        if isinstance(checkpoint, Mapping) and "model_state_dict" in checkpoint
        else checkpoint
    )
    if not isinstance(state_dict, Mapping):
        raise VideoProcessingError(
            AIModerationMessage.INVALID_VIOLENCE_CHECKPOINT.value
        )

    try:
        model.load_state_dict(state_dict)
    except (RuntimeError, TypeError) as exc:
        raise VideoProcessingError(
            AIModerationMessage.VIOLENCE_CHECKPOINT_MODEL_MISMATCH.value
        ) from exc