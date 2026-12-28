from dataclasses import FrozenInstanceError
import pytest
from replication.messages import BatchMessage, SyncRequest, SyncResponse, BATCH_HEADER_BYTES, vector_bytes


def test_messages_are_frozen_and_sized():
    b = BatchMessage(ops=())
    with pytest.raises(FrozenInstanceError):
        b.ops = ()
    assert BATCH_HEADER_BYTES == 8 and vector_bytes(5) == 40
    assert SyncRequest(vector={0: 1}).vector == {0: 1}
    assert SyncResponse(vector={}, ops=()).ops == ()
