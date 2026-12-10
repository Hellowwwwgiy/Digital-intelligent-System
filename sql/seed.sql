-- 初始化测试数据（用户、课程、选课）
-- 说明：materials / chunks 由 lab2/files.py 在启动时生成真实文件并写入，保证
--       文件、资料行、分块与向量 collection 一致，因此不在本脚本中重复插入。
-- 口令哈希算法：sha256("username:password")

use lab2;

insert into users (id, username, password_hash, display_name, role) values
(1, 't_zhang', 'f345c5267a16399773b62dced9b24e10295702f015090283c7f09e54c7ae3259', 'Prof. Zhang', 'teacher'),
(2, 't_li',    'ab3c2ad8b6e50c2040cc6cd506f76eb55c14b1e3d8343dc64189c02b94299795', 'Prof. Li',    'teacher'),
(3, 's_ann',   'c85334a1c1615d9df3de3556b5fc02abf088a7b301545f8e0347b6149a938ae1', 'Ann',         'student'),
(4, 's_bob',   '8c30d727fccf9221197ad5b08e2e3feaa38f636edde7ea7d3324e7e424be46b5', 'Bob',         'student'),
(5, 's_cara',  '2b12577eeec0ec249eb92011ca7d8f49bc3c5fb0ad5bb6a9a39b0c2da0f5d9ac', 'Cara',        'student');

insert into courses (id, code, title, teacher_id, capacity, description) values
(1, 'CS301', 'Database Systems',      1, 2,  'Normalization, indexing and transactions'),
(2, 'CS302', 'Information Retrieval', 2, 30, 'Vector search and retrieval augmented generation'),
(3, 'CS303', 'Research Seminar',      1, 1,  'Weekly reading group');

-- CS301 容量为 2，Ann 与 Bob 已选满，用于演示“容量不足”
insert into enrollments (course_id, student_id, status) values
(1, 3, 'active'),
(1, 4, 'active'),
(2, 4, 'active');
