"""Dữ liệu 3 video viết tay: lời thoại ĐÃ chuẩn hoá (chữ thay cho ký hiệu toán). Thuần Python."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SceneSpec:
    scene_class: str
    narration: str


@dataclass(frozen=True)
class ExampleSpec:
    name: str
    module: str
    title: str
    voice: str
    scenes: tuple[SceneSpec, ...]


PYTHAGORAS = ExampleSpec(
    name="pythagoras", module="pythagoras", title="Định lý Pythagoras", voice="hoaimy",
    scenes=(
        SceneSpec("PythagorasS1",
                  "Hôm nay chúng ta sẽ khám phá định lý Pythagoras, một trong những định lý nổi tiếng nhất "
                  "của hình học. Định lý này nói về mối liên hệ giữa ba cạnh của một tam giác vuông."),
        SceneSpec("PythagorasS2",
                  "Hãy bắt đầu với một tam giác vuông có hai cạnh góc vuông dài 3 và 4. "
                  "Cạnh còn lại, đối diện với góc vuông, được gọi là cạnh huyền."),
        SceneSpec("PythagorasS3",
                  "Bây giờ, trên mỗi cạnh của tam giác, ta dựng một hình vuông. "
                  "Hình vuông trên cạnh 3 có diện tích 9. Hình vuông trên cạnh 4 có diện tích 16. "
                  "Còn hình vuông trên cạnh huyền thì có diện tích là bao nhiêu?"),
        SceneSpec("PythagorasS4",
                  "Hãy cộng hai diện tích nhỏ lại. 9 cộng 16 bằng 25. "
                  "Đúng bằng diện tích hình vuông trên cạnh huyền! "
                  "Vậy cạnh huyền dài 5, vì 5 bình phương bằng 25."),
        SceneSpec("PythagorasS5",
                  "Một cách tổng quát, nếu hai cạnh góc vuông là a và b, còn cạnh huyền là c, "
                  "thì a bình phương cộng b bình phương bằng c bình phương. "
                  "Đây chính là định lý Pythagoras. Bạn hãy thử với những tam giác vuông khác nhé!"),
    ),
)

AREA_CURVE = ExampleSpec(
    name="area_curve", module="area_curve", title="Diện tích dưới đường cong", voice="namminh",
    scenes=(
        SceneSpec("AreaCurveS1",
                  "Làm thế nào để tính diện tích của một hình có biên cong? "
                  "Hôm nay ta sẽ tìm diện tích phía dưới đường cong y bằng x bình phương, từ 0 đến 3."),
        SceneSpec("AreaCurveS2",
                  "Đầu tiên, hãy vẽ đồ thị của hàm số này. Đường cong bắt đầu từ gốc tọa độ "
                  "và càng lúc càng dốc lên. Phần ta cần tính nằm giữa đường cong và trục hoành."),
        SceneSpec("AreaCurveS3",
                  "Ý tưởng là chia vùng này thành các hình chữ nhật mỏng. "
                  "Với 6 hình chữ nhật, tổng diện tích đã xấp xỉ giá trị cần tìm. "
                  "Khi ta dùng nhiều hình chữ nhật hơn, xấp xỉ càng chính xác."),
        SceneSpec("AreaCurveS4",
                  "Khi số hình chữ nhật tăng lên mãi, tổng diện tích tiến đến một giá trị chính xác. "
                  "Giá trị đó chính là tích phân của x bình phương từ 0 đến 3."),
        SceneSpec("AreaCurveS5",
                  "Tích phân này bằng 3 mũ 3 chia 3, tức là 27 chia 3, và bằng 9. "
                  "Vậy diện tích phía dưới đường cong là 9 đơn vị vuông."),
    ),
)

VECTOR_ADD = ExampleSpec(
    name="vector_add", module="vector_add", title="Cộng hai vector", voice="hoaimy",
    scenes=(
        SceneSpec("VectorAddS1",
                  "Vector là một đại lượng có cả độ lớn lẫn hướng, và ta thường vẽ nó bằng một mũi tên. "
                  "Hôm nay ta sẽ tìm hiểu cách cộng hai vector."),
        SceneSpec("VectorAddS2",
                  "Hãy xét vector u có tọa độ 2 và 1, nghĩa là đi sang phải 2 đơn vị rồi lên trên 1 đơn vị. "
                  "Vector v có tọa độ 1 và 3, nghĩa là sang phải 1 đơn vị và lên trên 3 đơn vị."),
        SceneSpec("VectorAddS3",
                  "Để cộng hai vector, ta đặt điểm đầu của v vào điểm cuối của u. "
                  "Mũi tên đi từ điểm đầu của u đến điểm cuối của v chính là tổng của hai vector."),
        SceneSpec("VectorAddS4",
                  "Về mặt tọa độ, ta chỉ cần cộng từng thành phần. 2 cộng 1 bằng 3, và 1 cộng 3 bằng 4. "
                  "Vậy tổng là vector có tọa độ 3 và 4."),
        SceneSpec("VectorAddS5",
                  "Nếu ta đổi thứ tự, đặt điểm đầu của u vào điểm cuối của v, ta vẫn đến cùng một điểm. "
                  "Vì vậy phép cộng vector có tính giao hoán, nghĩa là u cộng v bằng v cộng u."),
    ),
)

EXAMPLES = {e.name: e for e in (PYTHAGORAS, AREA_CURVE, VECTOR_ADD)}
