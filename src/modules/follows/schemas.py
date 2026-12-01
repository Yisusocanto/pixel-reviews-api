from src.schemas.config_base import ConfigBase


class FollowSummary(ConfigBase):
    total_followers: int
    total_following: int
    follows_you: bool
    following: bool
